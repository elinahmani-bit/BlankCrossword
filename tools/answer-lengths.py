#!/usr/bin/env python3
"""Answer lengths, desired against actual: the mix of word lengths a generated
grid asks for, and the mix of the collection's usable answers.

    python3 tools/answer-lengths.py

Free, no AI. The first run counts the slots of 300 generated grid patterns
(about 20 seconds) and caches them in data/length-demand.json. Also on the
🛠 Tools page (📊 Answer lengths). See generator/lengths.py.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'helper'))   # the generator package

from generator import collection, lengths  # noqa: E402


def main():
    rep = lengths.report(collection.read(collection.PATH))
    print('\n'.join(lengths.table(rep)))
    most = max(rep['rows'], key=lambda r: r['to_add'])
    print(f'result: most needed {most["label"]} letters, {most["to_add"]} to add')


if __name__ == '__main__':
    main()
