"""IssueLens: turn a GitHub issue into a contributor guide grounded in the repository's real code.

Entry points:
    * Web app      ``streamlit run app.py`` (repository root)
    * CLI          ``issuelens analyze owner/repo#123``
    * GitHub Action ``uses: MAYANKKONTEY/IssueLens@v1``

Library use::

    from issuelens.pipeline import run_analysis, bundle_to_markdown
    bundle = run_analysis("pallets/flask#5000", gemini_api_key=None, github_token=None)
    print(bundle_to_markdown(bundle))
"""

__version__ = "2.1.0"
