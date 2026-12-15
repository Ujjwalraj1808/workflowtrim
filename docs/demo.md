# Web app and public demo

Local: `pip install -r demo/requirements.txt`, then `streamlit run app.py`. Every scan of a repository is remembered (counts only, in `workflowtrim_history.db`, or the file named in `WORKFLOWTRIM_HISTORY`), and the **Trend** chart shows how its smells change from scan to scan. The public demo keeps no history.

Free public demo on [Streamlit Community Cloud](https://share.streamlit.io):

1. Sign in with GitHub and choose **Create app**.
2. Repository `Ujjwalraj1808/workflowtrim`, branch `dev/v1.4-fixes`, main file `demo/streamlit_app.py`.
3. Do **not** add a `GITHUB_TOKEN` secret: every visitor would use your token.

Without a token the demo reads at most 60 GitHub API calls an hour for all visitors together, and does not read run histories. The GitLab and Jenkins pages need no GitHub calls.

[Back](index.md)
