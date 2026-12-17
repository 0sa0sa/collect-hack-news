"""After: subscribe once, then apply the row edits Kyber pushes."""
import json
import random


class Live:
    def __init__(self, conn, sql):
        self.conn, self.sql = conn, sql
        self.channel = random.randrange(1, 2**62)
        self.after, self.n, self.bodies, self.rows = 0, 0, 0, []

    def first(self):
        self.sub, self.epoch, _ = self.conn.execute(
            "select id, epoch, lease from kyber.subscribe(%s, %s)", (self.channel, self.sql)).fetchone()
        while not self.rows:
            self.wait(2000)
        return self.rows

    def wait(self, ms=200):
        """Block until Postgres has edits (or `ms` passes); return the rows added."""
        added = []
        for seq, sub, body in self.conn.execute(
                "select seq, sub, body from kyber.next(%s, %s, %s, %s)",
                (self.channel, self.after, ms, self.epoch), prepare=True).fetchall():
            self.after = max(self.after, seq)
            body = json.loads(body)
            if sub != self.sub or "n" not in body or "error" in body:
                raise RuntimeError(f"unexpected message: {body}")  # reset, lost lease, refusal
            self.bodies += 1
            self.n += 1
            assert body["n"] == self.n, "a delivery is missing"
            if "rows" in body:
                self.rows = added = body["rows"]
            for op, i, *rest in body.get("edits", []):
                if op == "r":
                    del self.rows[i]
                elif op == "a":
                    self.rows.insert(i, rest[0])
                    added.append(rest[0])
                else:
                    self.rows.insert(rest[0], self.rows.pop(i))
            self.digest = body["digest"]
        return added

    def close(self):
        self.conn.execute("select kyber.unsubscribe(%s)", (self.sub,))
