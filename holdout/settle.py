import sqlite3, time


def settle(profile):
    """Wait until all that the client has acknowledged is in the database. It answers some requests before the commit, and stopping it then loses them.

    A notebook made last is the mark: all goes through one connection, so when it can be read from outside, so can what came before.
    """
    mark = profile.api("POST", "/folders", {"title": "mark"})["id"]
    for _ in range(600):
        con = sqlite3.connect(f"file:{profile.data / 'database.sqlite'}?mode=ro", uri=True, timeout=10)
        there = con.execute("select 1 from folders where id=?", (mark,)).fetchone()
        con.close()
        if there:
            return
        time.sleep(0.05)
    raise RuntimeError("the client did not commit")
