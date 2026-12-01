#!/usr/bin/env python3
"""Build freebuffSpeaker.nvda-addon.

An NVDA add-on package is a standard zip archive with the .nvda-addon
extension and manifest.ini at the root. Run this script from any computer
with Python 3 to rebuild the package:

    python build.py
"""

import os
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUTPUT = os.path.join(HERE, "freebuffSpeaker.nvda-addon")

# Files that go inside the package, with the path they get in the zip.
FILES = [
    "manifest.ini",
    "README.md",
    "LICENSE",
    os.path.join("globalPlugins", "freebuffSpeaker", "__init__.py"),
    os.path.join("doc", "en", "readme.md"),
]


def main():
    if os.path.exists(OUTPUT):
        os.remove(OUTPUT)
    with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as package:
        for name in FILES:
            package.write(os.path.join(HERE, name), name)
    print("Built %s" % OUTPUT)


if __name__ == "__main__":
    main()
