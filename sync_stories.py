"""Refresh the native GitHub Actions story menus. Never read story contents."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
WORKFLOWS = ("gunluk.yml", "radyo.yml")
BEGIN = "        # stories:begin\n"
END = "        # stories:end\n"
EMPTY = "TXT dosyası bulunamadı"
UNLISTED = "Listede olmayan tek TXT"


def story_choices(folder):
    names = []
    if folder.is_symlink():
        raise ValueError("stories bir klasör olmalı.")
    for path in folder.rglob("*"):
        if path.suffix.lower() != ".txt" or path.is_symlink() or not path.is_file():
            continue
        name = path.relative_to(folder).as_posix()
        if not name.isprintable() or "${{" in name:
            raise ValueError("TXT adında denetim karakteri veya Actions ifadesi kullanılamaz.")
        names.append(name)
    return sorted(names, key=lambda n: (n != "son-vapur.txt", n.casefold(), n)) or [EMPTY]


def resolve_choice(choice, workflow, root=ROOT, *, restored=None):
    """Resolve against the dispatch form, even when menu write access is disabled."""
    if choice != UNLISTED:
        return choice
    if restored and (restored / "selected-story.txt").is_file():
        name = (restored / "selected-story.txt").read_text(encoding="utf-8")
        if name == EMPTY or name not in story_choices(root / "stories"):
            raise ValueError("Önceki çalıştırmanın TXT dosyası stories içinde bulunamadı.")
        return name
    form = (root / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    if form.count(BEGIN) != 1 or form.count(END) != 1 or form.index(BEGIN) > form.index(END):
        raise ValueError("Hikâye menüsü okunamadı.")
    lines = form.split(BEGIN)[1].split(END)[0].splitlines()
    listed = {json.loads(line.strip()[2:]) for line in lines if line.strip().startswith("- ")}
    if UNLISTED not in listed:
        raise ValueError("Hikâye menüsü eski. Sayfayı yenileyip dosyayı doğrudan seçin.")
    extra = [name for name in story_choices(root / "stories") if name != EMPTY and name not in listed]
    if not extra:
        raise ValueError("Listede olmayan TXT yok. Sayfayı yenileyip kitabı adıyla seçin.")
    if len(extra) > 1:
        raise ValueError(f"Listede olmayan {len(extra)} TXT var. Önce hikâye listesini güncelleyin.")
    print(f"Seçilen hikâye · {extra[0]}", flush=True)
    return extra[0]


def sync(root=ROOT, *, check=False):
    options = [json.dumps(name, ensure_ascii=False) for name in [*story_choices(root / "stories"), UNLISTED]]
    menu = f"        default: {options[0]}\n        options:\n"
    menu += "".join(f"          - {name}\n" for name in options)
    changes = {}
    for name in WORKFLOWS:
        path = root / ".github" / "workflows" / name
        if path.is_symlink():
            raise ValueError(f"{name} normal bir dosya olmalı.")
        content = path.read_text(encoding="utf-8")
        if content.count(BEGIN) != 1 or content.count(END) != 1 or content.index(BEGIN) > content.index(END):
            raise ValueError(f"{name} içinde hikâye listesi işaretleri hatalı.")
        updated = content.split(BEGIN)[0] + BEGIN + menu + END + content.split(END)[1]
        if updated != content:
            changes[path] = updated
    if not check:
        for path, updated in changes.items():
            path.write_text(updated, encoding="utf-8", newline="\n")
    return bool(changes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if sync(check=args.check):
        if args.check:
            raise SystemExit("Hikâye menüleri güncel değil.")
        print("İki hikâye menüsü de yenilendi.")
    else:
        print("Hikâye menüleri güncel.")
