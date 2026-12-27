"""The wrapper refuses a profile outside a tmp folder. Source of truth: only our own rule. Usage: check_guard.py WORKDIR"""
import sys
from pathlib import Path
from joplin_ref import Profile, Refused, throwaway

work = Path(sys.argv[1]).resolve()
work.mkdir(parents=True, exist_ok=True)
link = work / "link"
link.unlink(missing_ok=True)
link.symlink_to("/home/nobody")
foreign = work / "foreign"
foreign.mkdir(exist_ok=True)
refuse = ["/home/nobody/profile", "/home/nobody/tmp", "/home/nobody/tmp/.config/joplin", "/home/nobody/.joplin-x/tmp/p",
          link / "p", foreign, "/tmp/../home/nobody/p"]
wrong = 0
for path in refuse:
    try:
        print("NOT REFUSED", throwaway(path))
        wrong += 1
    except Refused as e:
        print("refused:", e)
print("accepted:", Profile(work / "fine").dir)
link.unlink()
sys.exit(wrong)
