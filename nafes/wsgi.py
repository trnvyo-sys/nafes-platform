import os
from .app import create_app

app = create_app(node_role=os.environ.get("NODE_ROLE", "central"))
