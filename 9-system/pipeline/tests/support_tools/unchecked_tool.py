"""A deliberately broken tool: it returns success without running any checks."""

import sys

from jobpipe.tool import Success, Tool, argument_parser


def handler(_args):
    return Success(data={"anything": True}, checks=[])


if __name__ == "__main__":
    sys.exit(Tool("unchecked_tool", "sourcing", argument_parser("unchecked_tool"), handler).main())
