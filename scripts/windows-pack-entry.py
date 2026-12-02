"""Entry point shared by the packaged Windows window and bridge."""

from pathlib import Path
import sys

from dsnative.__main__ import main


if __name__ == "__main__":
    if Path(sys.executable).stem.casefold() == "dsnative":
        sys.argv[1:1] = ["app"]
    sys.exit(main())
