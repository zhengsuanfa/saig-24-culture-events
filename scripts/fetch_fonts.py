"""Fetch OFL-1.1 Noto CJK SC variable fonts from the official google/fonts repo,
verify SHA-256, and instantiate the static weights used by the poster/report renderers.
Fonts are not committed (size); this script is idempotent and run by scripts/init.sh."""
import hashlib, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "backend" / "assets" / "fonts"
SRC = ROOT / "_src"
FILES = {
    "NotoSerifSC-VF.ttf": ("https://github.com/google/fonts/raw/main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf",
                           "050080d9255a86808f2945bffac582b31ef32bc36411ce29563b4961670c66f9"),
    "NotoSansSC-VF.ttf": ("https://github.com/google/fonts/raw/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf",
                          "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da"),
    "OFL.txt": ("https://github.com/google/fonts/raw/main/ofl/notoserifsc/OFL.txt",
                "5e0da210fb04058a8c0087985d2d456b931c2579811a49655721d3cf0c36b6d6"),
}
INSTANCES = {  # output name -> (source, wght)
    "NotoSerifSC-Black.ttf": ("NotoSerifSC-VF.ttf", 900),
    "NotoSerifSC-SemiBold.ttf": ("NotoSerifSC-VF.ttf", 600),
    "NotoSansSC-Regular.ttf": ("NotoSansSC-VF.ttf", 400),
    "NotoSansSC-Bold.ttf": ("NotoSansSC-VF.ttf", 700),
}


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    SRC.mkdir(parents=True, exist_ok=True)
    for name, (url, digest) in FILES.items():
        p = SRC / name
        if not p.exists() or sha(p) != digest:
            print(f"download {name} <- {url}")
            urllib.request.urlretrieve(url, p)
        if sha(p) != digest:
            print(f"SHA-256 mismatch for {name}", file=sys.stderr)
            return 1
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer
    for out, (src, w) in INSTANCES.items():
        target = ROOT / out
        if target.exists() and target.stat().st_size > 1_000_000:
            continue
        print(f"instantiate {out} (wght={w})")
        font = TTFont(SRC / src)
        static = instancer.instantiateVariableFont(font, {"wght": w}, updateFontNames=False)
        static.save(target)
    (ROOT / "OFL.txt").write_bytes((SRC / "OFL.txt").read_bytes())
    print("fonts ready:", ", ".join(sorted(INSTANCES)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
