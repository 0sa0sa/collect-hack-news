"""Before: ask for the whole list again, every `interval` seconds."""
import time


class Poll:
    def __init__(self, conn, sql, interval):
        self.conn, self.sql, self.interval = conn, sql, interval
        self.queries = 0
        self.next_at = time.monotonic()

    def first(self):
        return self.refetch()

    def refetch(self):
        self.queries += 1
        return self.conn.execute(self.sql).fetchall()

    def wait(self):
        """Sleep to the next tick, then return every row."""
        self.next_at = max(self.next_at + self.interval, time.monotonic())
        time.sleep(max(0, self.next_at - time.monotonic()))
        return self.refetch()
