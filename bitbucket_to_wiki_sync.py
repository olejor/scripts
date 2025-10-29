#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# MIT License
#
# Copyright (c) 2025 Ole Jørgensen
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
# THE SOFTWARE.
#
# -----------------------------------------------------------------------------
# bitbucket_to_wiki_sync.py
#
# Syncs markdown in README.md files from Bitbucket repositories into Confluence 
# pages. Converts Mermaid diagrams to PNG and uploads them automatically.
#
# Usage:
#   python3 bitbucket_to_wiki_sync.py
#   python3 bitbucket_to_wiki_sync.py --help
#
# Required Environment Variables:
#   BITBUCKET_BASE_URL       e.g. https://bitbucket.example.com
#   BITBUCKET_PROJECT_KEY    e.g. MYPROJECT
#   BITBUCKET_USERNAME
#   BITBUCKET_PASSWORD
#   CONFLUENCE_BASE_URL      e.g. https://wiki.example.com
#   CONFLUENCE_SPACE_KEY     e.g. DEV
#   CONFLUENCE_USERNAME
#   CONFLUENCE_PASSWORD
#
# Dependencies:
#   pip install requests markdown2
#   npm install -g @mermaid-js/mermaid-cli
#
# Example:
#   export BITBUCKET_BASE_URL="https://bitbucket.example.com"
#   export BITBUCKET_PROJECT_KEY="MYPROJ"
#   export CONFLUENCE_SPACE_KEY="DEV"
#   python3 bitbucket_to_wiki_sync.py
#
# -----------------------------------------------------------------------------

import os
import re
import sys
import requests
from requests.auth import HTTPBasicAuth
import subprocess
import tempfile
from markdown2 import markdown

# Configurations (from environment variables)
BITBUCKET_BASE_URL = os.getenv('BITBUCKET_BASE_URL')
BITBUCKET_PROJECT_KEY = os.getenv('BITBUCKET_PROJECT_KEY')
BITBUCKET_USERNAME = os.getenv('BITBUCKET_USERNAME')
BITBUCKET_PASSWORD = os.getenv('BITBUCKET_PASSWORD')

CONFLUENCE_BASE_URL = os.getenv('CONFLUENCE_BASE_URL')
CONFLUENCE_SPACE_KEY = os.getenv('CONFLUENCE_SPACE_KEY')
CONFLUENCE_USERNAME = os.getenv('CONFLUENCE_USERNAME')
CONFLUENCE_PASSWORD = os.getenv('CONFLUENCE_PASSWORD')

bitbucket_auth = HTTPBasicAuth(BITBUCKET_USERNAME, BITBUCKET_PASSWORD)
confluence_auth = HTTPBasicAuth(CONFLUENCE_USERNAME, CONFLUENCE_PASSWORD)


def print_help():
    """Prints help and usage information"""
    print("""
bitbucket_to_wiki_sync.py — Sync README.md from Bitbucket repos to Confluence wiki

This script scans all repositories in a Bitbucket project,
finds README.md files, converts them to HTML (including Mermaid diagrams),
and creates or updates corresponding Confluence pages.

USAGE:
    python3 bitbucket_to_wiki_sync.py [--help]

ENVIRONMENT VARIABLES:
    BITBUCKET_BASE_URL       Base URL of your Bitbucket instance
    BITBUCKET_PROJECT_KEY    Project key (e.g. MYPROJ)
    BITBUCKET_USERNAME       Bitbucket username
    BITBUCKET_PASSWORD       Bitbucket password or app password
    CONFLUENCE_BASE_URL      Base URL of your Confluence instance
    CONFLUENCE_SPACE_KEY     Space key (e.g. DOCS)
    CONFLUENCE_USERNAME      Confluence username
    CONFLUENCE_PASSWORD      Confluence password or API token

DEPENDENCIES:
    pip install requests markdown2
    npm install -g @mermaid-js/mermaid-cli

EXAMPLE:
    export BITBUCKET_BASE_URL="https://bitbucket.example.com"
    export BITBUCKET_PROJECT_KEY="MYPROJ"
    export CONFLUENCE_SPACE_KEY="DOCS"
    python3 git_to_wiki_sync.py

NOTES:
    • Each repo's README.md becomes a Confluence page.
    • Mermaid diagrams are rendered as PNGs via mermaid-cli.
    • Pages are stored under a 'Components' page inside the project section.
    """)


def get_confluence_page(title, parent_id=None):
    """Fetches a Confluence page by title, optionally under a parent"""
    url = f"{CONFLUENCE_BASE_URL}/rest/api/content"
    params = {
        'spaceKey': CONFLUENCE_SPACE_KEY,
        'title': title,
        'expand': 'body.storage,version,ancestors'
    }
    response = requests.get(url, auth=confluence_auth, params=params)
    response.raise_for_status()
    data = response.json()

    for page in data.get('results', []):
        if parent_id:
            if any(ancestor['id'] == parent_id for ancestor in page.get('ancestors', [])):
                return page
        else:
            return page
    return None


def ensure_components_page():
    """Ensures a 'Components' page exists under the project and returns its ID"""
    project_title = f"Project: {BITBUCKET_PROJECT_KEY}"
    project_page = get_confluence_page(project_title)
    if not project_page:
        raise Exception(f"Project page '{project_title}' does not exist. Please create it first.")

    components_page = get_confluence_page("Components", parent_id=project_page['id'])
    if not components_page:
        print("Creating 'Components' page...")
        url = f"{CONFLUENCE_BASE_URL}/rest/api/content"
        payload = {
            "type": "page",
            "title": "Components",
            "space": {"key": CONFLUENCE_SPACE_KEY},
            "ancestors": [{"id": project_page['id']}],
            "body": {
                "storage": {
                    "value": "<h1>Repository Documentation</h1>",
                    "representation": "storage"
                }
            }
        }
        response = requests.post(url, auth=confluence_auth, json=payload)
        response.raise_for_status()
        components_page = response.json()
        print("Created 'Components' page.")
    return components_page['id']


def extract_mermaid_blocks(markdown_text):
    """Extracts Mermaid code blocks from Markdown"""
    pattern = re.compile(r'```mermaid(.*?)```', re.DOTALL)
    return pattern.findall(markdown_text)


def render_mermaid_to_image(mermaid_code, output_path):
    """Renders Mermaid diagram to a PNG image using mermaid-cli"""
    temp_mermaid_file = tempfile.NamedTemporaryFile(delete=False, suffix=".mmd")
    temp_mermaid_file.write(mermaid_code.encode('utf-8'))
    temp_mermaid_file.close()
    subprocess.run(["mmdc", "-i", temp_mermaid_file.name, "-o", output_path], check=True)
    os.unlink(temp_mermaid_file.name)


def upload_attachment(page_id, image_path):
    """Uploads an image attachment to a Confluence page"""
    url = f"{CONFLUENCE_BASE_URL}/rest/api/content/{page_id}/child/attachment"
    headers = {"X-Atlassian-Token": "no-check"}
    with open(image_path, 'rb') as f:
        files = {'file': (os.path.basename(image_path), f, 'image/png')}
        response = requests.post(url, headers=headers, auth=confluence_auth, files=files)
        response.raise_for_status()
        attachment = response.json()['results'][0]
        return attachment['title']


def get_repos():
    """Fetches repositories in a Bitbucket project"""
    url = f"{BITBUCKET_BASE_URL}/rest/api/1.0/projects/{BITBUCKET_PROJECT_KEY}/repos"
    repos = []
    start = 0
    while True:
        response = requests.get(url, auth=bitbucket_auth, params={"start": start})
        response.raise_for_status()
        data = response.json()
        repos.extend(data.get('values', []))
        if data.get('isLastPage', True):
            break
        start = data.get('nextPageStart')
    return repos


def get_readme(repo_slug):
    """Fetches README.md from a repository"""
    url = f"{BITBUCKET_BASE_URL}/rest/api/1.0/projects/{BITBUCKET_PROJECT_KEY}/repos/{repo_slug}/browse/README.md"
    response = requests.get(url, auth=bitbucket_auth)
    if response.status_code == 200:
        content = response.json().get('lines', [])
        return "\n".join(line['text'] for line in content)
    return None


def create_or_update_repo_page(repo_name, html_content, image_paths, parent_id):
    """Creates or updates a repository page under the 'Components' page"""
    existing_page = get_confluence_page(repo_name, parent_id=parent_id)
    if existing_page:
        page_id = existing_page['id']
        version = existing_page['version']['number'] + 1
    else:
        page_id = None
        version = 1

    image_macros = {}
    for local_path in image_paths:
        uploaded_image_name = upload_attachment(page_id, local_path) if page_id else os.path.basename(local_path)
        image_macros[local_path] = (
            f'<p><ac:image ac:title="{uploaded_image_name}">'
            f'<ri:attachment ri:filename="{uploaded_image_name}" /></ac:image></p>'
        )

    for i, local_path in enumerate(image_paths):
        html_content = html_content.replace(f"<!--MERMAID_PLACEHOLDER_{i}-->", image_macros[local_path])

    payload = {
        "type": "page",
        "title": repo_name,
        "space": {"key": CONFLUENCE_SPACE_KEY},
        "ancestors": [{"id": parent_id}],
        "body": {"storage": {"value": html_content, "representation": "storage"}},
        "version": {"number": version}
    }

    if page_id:
        url = f"{CONFLUENCE_BASE_URL}/rest/api/content/{page_id}"
        response = requests.put(url, auth=confluence_auth, json=payload)
        print(f"Updated Confluence page: {repo_name}")
    else:
        url = f"{CONFLUENCE_BASE_URL}/rest/api/content"
        response = requests.post(url, auth=confluence_auth, json=payload)
        print(f"Created Confluence page: {repo_name}")
    response.raise_for_status()


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print_help()
        sys.exit(0)

    components_page_id = ensure_components_page()
    repos = get_repos()

    for repo in repos:
        repo_slug = repo['slug']
        repo_name = repo['name']
        print(f"Processing repository: {repo_name}")

        readme_content = get_readme(repo_slug)
        if not readme_content:
            print(f"No README.md found in {repo_name}. Skipping.")
            continue

        mermaid_blocks = extract_mermaid_blocks(readme_content)
        html_content = markdown(readme_content)

        image_paths = []
        for i, mermaid_code in enumerate(mermaid_blocks):
            placeholder = f"<!--MERMAID_PLACEHOLDER_{i}-->"
            html_content = html_content.replace(f"<pre><code>mermaid{mermaid_code}</code></pre>", placeholder)
            output_path = f"{repo_slug}_mermaid_{i}.png"
            render_mermaid_to_image(mermaid_code, output_path)
            image_paths.append(output_path)

        create_or_update_repo_page(repo_name, html_content, image_paths, components_page_id)


if __name__ == '__main__':
    main()
