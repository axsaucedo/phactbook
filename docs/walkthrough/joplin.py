"""A made-up Joplin profile for the walkthrough, driven by Joplin's own client.

    uv run --locked python docs/walkthrough/joplin.py make      a profile with nine notes, in ./tmp/demo/joplin
    uv run --locked python docs/walkthrough/joplin.py change    somebody edits two notes in Joplin
    uv run --locked python docs/walkthrough/joplin.py back      a new empty profile takes the export in ./tmp/demo/back

It uses the wrapper of the checks, which refuses any folder outside ./tmp. It cannot open a real profile.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "tmp/demo"
sys.path.insert(0, str(ROOT / "tests"))
from joplin_ref import Profile  # noqa: E402
from settle import settle  # noqa: E402


def make():
    p = Profile(DEMO / "joplin")
    with p.server():
        book = lambda title, parent="": p.api("POST", "/folders", {"title": title, "parent_id": parent})["id"]
        note = lambda title, body, parent, **more: p.api("POST", "/notes", {"title": title, "body": body, "parent_id": parent, **more})["id"]
        home, work = book("Home"), book("Work & Play!")
        boat = book("Boat", home)
        list_ = note("Things to buy", "- rope, 20 metres\n- a new gasket\n", boat)
        note("Trip to the island", f"Take the noon boat. Bring [the list](:/{list_}).\n", home)
        note("Call the harbour master", "Ask about the winter berth.\n", home, is_todo=1)
        note("Pay the mooring", "Done by bank transfer.\n", home, is_todo=1, todo_completed=1764000000000)
        note("潮の満ち干", "満潮は一日に二回。\n", boat)
        note("Meeting: who has the key?", "| Who | Key |\n|---|---|\n| Ana | gate |\n| Bo | shed |\n", work)
        note("No end of line", "The last line has none", work)
        gone = note("Old idea", "In the trash.\n", work)
        p.api("DELETE", f"/notes/{gone}")
        note("Lost", "Its notebook does not exist.\n", "0123456789abcdef0123456789abcdef")
        settle(p)
    print("A made-up Joplin profile with nine notes is in tmp/demo/joplin/profile")


def change():
    p = Profile(DEMO / "joplin", new=False)
    with p.server():
        ids = {n["title"]: n["id"] for n in p.all("/notes")}
        p.api("PUT", f"/notes/{ids['Things to buy']}", {"body": "- rope, 30 metres\n- a new gasket\n"})
        p.api("PUT", f"/notes/{ids['Call the harbour master']}", {"body": "Ask about the winter berth, and the price.\n"})
        settle(p)
    print("Joplin has a new text for 'Things to buy' and 'Call the harbour master'")


def back():
    p = Profile(DEMO / "joplin-empty")
    p.run("batch", DEMO / "back/into-empty.txt")
    books = {f["id"]: f for f in p.rows("folders")}

    def path(i):
        return path(books[i]["parent_id"]) + [books[i]["title"]] if i in books else []
    print("Joplin's own import made these notes, in a new profile:")
    for where, title in sorted((" / ".join(path(n["parent_id"])), n["title"]) for n in p.rows("notes")):
        print(f"  {where}  |  {title}")


if __name__ == "__main__":
    {"make": make, "change": change, "back": back}[sys.argv[1]]()
