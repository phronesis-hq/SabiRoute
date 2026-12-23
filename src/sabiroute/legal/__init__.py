"""S4b (WP-06, Phase 85): owner-approved legal, pricing and disclosure pages.

The pages are plain text carried in owner-approved content records under
``docs/legal/`` and rendered through the claim-free template in
``templates/``. A page is served only when its record carries an owner
approval (see :func:`sabiroute.legal.content.is_published`); with no approved
record the page is absent (404) and unlinked. This package holds no pricing,
no legal wording and no claims of its own — only the gate and the layout.
"""

from __future__ import annotations
