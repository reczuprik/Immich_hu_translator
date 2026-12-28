"""``python -m hu_search``, configured by the HU_SEARCH_* environment variables."""

import asyncio
import logging
import os
import sys

from hu_search.config import from_env
from hu_search.service import serve


def main() -> None:
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    try:
        settings = from_env(os.environ)
    except ValueError as problem:
        sys.exit(str(problem))
    asyncio.run(serve(settings))


if __name__ == '__main__':
    main()
