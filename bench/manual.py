"""Build the text-only release from verified source bytes."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install


def build():
    bundle = install.payload(True, "main")
    main, marker = bundle["SKILL.md"].decode().rstrip().rsplit("\n", 1)
    parts = [main.strip()]
    for k in ("diagnosis", "imaging", "medicines", "wellness", "evidence"):
        relative = "references/"+k+".md"
        body = bundle[relative].decode().strip()
        title = body.splitlines()[0][3:]
        parts[0] = parts[0].replace(f"[{title}]({relative})", f"《{title}》")
        parts.append(body)
    if "](references/" in parts[0] or not marker.startswith("文件末行 ·"):
        raise ValueError("routing or marker mismatch")
    return ("\n\n".join([*parts,marker])+"\n").encode()


if __name__ == "__main__":
    with Path(sys.argv[1]).open("xb") as out:
        out.write(build())
