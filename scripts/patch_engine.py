"""Apply narrowly scoped integration hooks to the pinned, unmodified engine."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "upstream" / "dRally"


def replace(filename, old, new, marker):
    path = SOURCE / filename
    text = path.read_text()
    if marker in text:
        return
    if text.count(old) != 1:
        raise SystemExit(f"Unexpected upstream source in {filename}; refusing to patch")
    path.write_text(text.replace(old, new), encoding="utf-8")


def main():
    replace("drally.c", "int main(int argc, char * argv[]){",
            "int drmp_quickrace(int argc, char **argv);\n\nint main(int argc, char * argv[]){\n"
            "    if (drmp_quickrace(argc, argv)) return 0;\n    SDL_SetMainReady();", "if (drmp_quickrace")
    replace("race_main.c", '#include "drally_structs_free.h"',
            '#include "drally_structs_free.h"\n\nint drmp_frame(void);', "int drmp_frame(void);")
    replace("race_main.c", "if(D(___243d14h) != 0) break;",
            "if(D(___243d14h) != 0 || drmp_frame()) break;", "|| drmp_frame()")


if __name__ == "__main__":
    main()
