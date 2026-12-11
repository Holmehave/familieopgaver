"""Behavioral tests for the standalone Familieopgaver action API."""

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit

import app


class FakeHandler:
    def __init__(self, token, payload):
        self.headers = {
            "Authorization": "Bearer " + token,
            "Content-Length": str(len(json.dumps(payload).encode())),
            "Content-Type": "application/json",
        }
        self.rfile = io.BytesIO(json.dumps(payload).encode())
        self.response = None

    def reply(self, body=b"", status=200, kind=None):
        self.response = (status, json.loads(body))
        return self.response


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        app.DB = Path(self.tmp.name) / "test.sqlite3"
        app.API_CHILD_ACTION_KEY = "test-child-key"
        app.API_PARENT_ACTION_KEY = "test-parent-key"
        os.environ["ADMIN_PASSWORD"] = "ExampleAdminPassword123!"
        app.initialize()
        with app.connect() as db:
            app.add_user(db, "Testbarn", "testpassword123", False)
            self.child_id = db.execute("SELECT id FROM users WHERE name='Testbarn'").fetchone()[0]
            self.task_id = db.execute(
                "INSERT INTO tasks(title, coins, approval, daily, repeat, period, created, active)"
                " VALUES('Testopgave', 6, 1, 1, 'daily', 'any', ?, 1)",
                (app.today(),)
            ).lastrowid
            db.execute("INSERT INTO assignments(task_id,child_id,active) VALUES(?,?,1)",
                       (self.task_id, self.child_id))
            self.reward_id = db.execute(
                "INSERT INTO rewards(title,cost,active,selected_only) VALUES('Biograftur',5,1,0)"
            ).lastrowid
            db.execute("UPDATE users SET coins=11 WHERE id=?", (self.child_id,))

    def action(self, action, payload, token="test-child-key"):
        req = FakeHandler(token, payload)
        app.Handler.api_v1_action(req, app.connect(), urlsplit("/api/v1/actions/" + action))
        return req.response

    def test_avatar_style_troll_icons_are_published_by_app(self):
        for action, filename in (
            ("complete", "thumb-troll.png"),
            ("redeem", "redeem-troll.png"),
        ):
            image = (app.PWA_DIR / filename).read_bytes()
            self.assertTrue(image.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(app.PWA_ASSETS[f"/pwa/{filename}"],
                             (filename, "image/png"))
        app.API_KEY = "read-only-test-token"
        req = FakeHandler("read-only-test-token", {})
        with app.connect() as db:
            status, body = app.Handler.api_v1(req, db, urlsplit("/api/v1/overview"))
        self.assertEqual(status, 200)
        self.assertEqual(body["action_icons"], {
            "complete": "/pwa/thumb-troll.png",
            "redeem": "/pwa/redeem-troll.png",
        })

    def test_shared_celebration_artwork_and_api(self):
        for kind in ("complete", "requested", "approved"):
            asset = f"/pwa/celebration-{kind}.webp"
            filename, mime = app.PWA_ASSETS[asset]
            self.assertEqual(mime, "image/webp")
            picture = (app.PWA_DIR / filename).read_bytes()
            self.assertTrue(picture.startswith(b"RIFF"))
            self.assertEqual(picture[8:12], b"WEBP")
        app.API_KEY = "read-only-test-token"
        req = FakeHandler("read-only-test-token", {})
        with app.connect() as db:
            status, body = app.Handler.api_v1(req, db, urlsplit("/api/v1/overview"))
        self.assertEqual(status, 200)
        self.assertEqual(body["celebration_icons"], {
            kind: f"/pwa/celebration-{kind}.webp"
            for kind in ("complete", "requested", "approved")
        })

    def test_pwa_child_redemption_also_requires_parent_approval(self):
        with app.connect() as db, db:
            child = db.execute("SELECT * FROM users WHERE id=?", (self.child_id,)).fetchone()
            fields = {"id": str(self.reward_id), "request_id": "1" * 32}
            app.mutate(db, "redeem", child, lambda key: fields.get(key, ""), {})
            redemption = db.execute(
                "SELECT status,paid FROM redemptions WHERE request_id=?", ("1" * 32,)
            ).fetchone()
            self.assertEqual(redemption["status"], "requested")
            self.assertEqual(redemption["paid"], 5)
            self.assertEqual(db.execute("SELECT coins FROM users WHERE id=?",
                                        (self.child_id,)).fetchone()[0], 11)

    def test_reward_request_requires_parent_approval(self):
        payload = {"child_id": self.child_id, "reward_id": self.reward_id,
                   "request_id": "b" * 32}
        self.assertEqual(self.action("redeem", payload)[0], 200)
        # Replayed requests do not create a second redemption.
        self.assertEqual(self.action("redeem", payload)[0], 200)
        with app.connect() as db:
            row = db.execute("SELECT id,status FROM redemptions WHERE request_id=?",
                             (payload["request_id"],)).fetchone()
            self.assertEqual(row["status"], "requested")
            self.assertEqual(db.execute("SELECT coins FROM users WHERE id=?",
                                        (self.child_id,)).fetchone()[0], 11)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM redemptions").fetchone()[0], 1)
            with db:
                app.review_reward_request(db, row["id"], approve=True)
            self.assertEqual(db.execute("SELECT coins FROM users WHERE id=?",
                                        (self.child_id,)).fetchone()[0], 6)
            self.assertEqual(db.execute("SELECT status FROM redemptions WHERE id=?",
                                        (row["id"],)).fetchone()[0], "pending")
            with db:
                app.review_reward_request(db, row["id"], approve=True)
            self.assertEqual(db.execute("SELECT coins FROM users WHERE id=?",
                                        (self.child_id,)).fetchone()[0], 6)

    def test_reward_rejection_does_not_spend_coins(self):
        payload = {"child_id": self.child_id, "reward_id": self.reward_id,
                   "request_id": "c" * 32}
        self.assertEqual(self.action("redeem", payload)[0], 200)
        with app.connect() as db:
            row = db.execute("SELECT id FROM redemptions WHERE request_id=?",
                             (payload["request_id"],)).fetchone()
            with db:
                app.review_reward_request(db, row["id"], approve=False)
            self.assertEqual(db.execute("SELECT coins FROM users WHERE id=?",
                                        (self.child_id,)).fetchone()[0], 11)
            self.assertEqual(db.execute("SELECT status FROM redemptions WHERE id=?",
                                        (row["id"],)).fetchone()[0], "rejected")

    def test_reward_request_repeated_for_same_reward_is_suppressed(self):
        for req_id in ("d" * 32, "e" * 32):
            self.assertEqual(self.action("redeem", {
                "child_id": self.child_id, "reward_id": self.reward_id,
                "request_id": req_id
            })[0], 200)
        with app.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM redemptions").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT coins FROM users WHERE id=?",
                                        (self.child_id,)).fetchone()[0], 11)

    def test_reward_approval_rechecks_balance(self):
        self.assertEqual(self.action("redeem", {
            "child_id": self.child_id, "reward_id": self.reward_id,
            "request_id": "f" * 32
        })[0], 200)
        with app.connect() as db:
            row = db.execute("SELECT id FROM redemptions").fetchone()
            db.execute("UPDATE users SET coins=0 WHERE id=?", (self.child_id,))
            db.commit()
            with self.assertRaises(ValueError):
                with db:
                    app.review_reward_request(db, row["id"], approve=True)
            self.assertEqual(db.execute("SELECT status FROM redemptions WHERE id=?",
                                        (row["id"],)).fetchone()[0], "requested")

    def test_parent_only(self):
        payload = {"child_id": self.child_id, "delta": 5}
        self.assertEqual(self.action("adjust-coins", payload)[0], 403)
        self.assertEqual(self.action("adjust-coins", payload, "test-parent-key")[0], 200)

    def test_completion_without_password_follows_approval_setting(self):
        # The kitchen screen is authorized with the child-action API token.
        # It never asks for an extra confirmation or child password.
        payload = {"child_id": self.child_id, "task_id": self.task_id}
        self.assertEqual(self.action("complete", payload)[0], 200)
        with app.connect() as db:
            self.assertEqual(db.execute(
                "SELECT status FROM completions WHERE task_id=?", (self.task_id,)
            ).fetchone()[0], "pending")
            self.assertEqual(db.execute(
                "SELECT coins FROM users WHERE id=?", (self.child_id,)
            ).fetchone()[0], 11)
        # Repeated taps do not grant any additional coins.
        self.assertEqual(self.action("complete", payload)[0], 200)
        with app.connect() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM completions WHERE task_id=?", (self.task_id,)
            ).fetchone()[0], 1)

    def test_completion_and_parent_approval(self):
        payload = {"child_id": self.child_id, "task_id": self.task_id,
                   "child_password": "testpassword123"}
        self.assertEqual(self.action("complete", payload)[0], 200)
        with app.connect() as db:
            self.assertEqual(db.execute(
                "SELECT status FROM completions WHERE task_id=?", (self.task_id,)
            ).fetchone()[0], "pending")
        approval = {"child_id": self.child_id, "task_id": self.task_id, "day": app.today()}
        self.assertEqual(self.action("approve", approval, "test-parent-key")[0], 200)
        with app.connect() as db:
            self.assertEqual(db.execute("SELECT coins FROM users WHERE id=?", (self.child_id,)).fetchone()[0], 17)


    def test_completion_without_approval_awards_coins_immediately(self):
        with app.connect() as db:
            db.execute("UPDATE tasks SET approval=0 WHERE id=?", (self.task_id,))
            db.commit()
        payload = {"child_id": self.child_id, "task_id": self.task_id,
                   "child_password": "testpassword123"}
        self.assertEqual(self.action("complete", payload)[0], 200)
        with app.connect() as db:
            row = db.execute(
                "SELECT status FROM completions WHERE task_id=?", (self.task_id,)
            ).fetchone()
            self.assertEqual(row[0], "done")
            self.assertEqual(
                db.execute("SELECT coins FROM users WHERE id=?", (self.child_id,)).fetchone()[0],
                17
            )
        # A repeat tap cannot award the coins twice.
        self.assertEqual(self.action("complete", payload)[0], 200)
        with app.connect() as db:
            self.assertEqual(
                db.execute("SELECT coins FROM users WHERE id=?", (self.child_id,)).fetchone()[0],
                17
            )



if __name__ == "__main__":
    unittest.main()
