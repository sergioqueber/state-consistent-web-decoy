"""Release policies share a read operation and a publication event."""
import random
import sqlite3


class Static:
    def read(self):
        return 1

    def publish(self):
        pass


class Randomized(Static):
    def __init__(self, seed):
        self.random = random.Random(seed)

    def read(self):
        return self.random.choice((1, 2))


class Reference:
    """The documentation publisher stores its current edition on disk."""
    def __init__(self, root):
        self.path = root / "edition"
        if not self.path.exists():
            self.path.write_text("1")

    def read(self):
        return int(self.path.read_text())

    def publish(self):
        temp = self.path.with_suffix(".tmp")
        temp.write_text("2")
        temp.replace(self.path)


class Stateful:
    def __init__(self, root):
        self.db = sqlite3.connect(root / "persona.sqlite")
        with self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS persona (id INTEGER PRIMARY KEY, edition INTEGER)")
            self.db.execute("INSERT OR IGNORE INTO persona VALUES (1, 1)")

    def read(self):
        return self.db.execute("SELECT edition FROM persona WHERE id = 1").fetchone()[0]

    def publish(self):
        with self.db:
            self.db.execute("UPDATE persona SET edition = 2 WHERE id = 1")


def make_policy(name, root, seed):
    factories = {
        "reference": lambda: Reference(root),
        "static": Static,
        "randomized": lambda: Randomized(seed),
        "stateful": lambda: Stateful(root),
    }
    return factories[name]()
