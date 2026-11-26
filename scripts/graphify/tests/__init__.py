import os

# The tests choose their own configuration and output: a user's CODE_GRAPH_* settings must not leak in.
for variable in ("CODE_GRAPH_OUT", "CODE_GRAPH_SPEC"):
    os.environ.pop(variable, None)
