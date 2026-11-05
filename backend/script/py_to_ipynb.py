"""Convert a percent-format Python script (`# %%` / `# %% [markdown]` cells) into a Jupyter notebook.

Usage: python script/py_to_ipynb.py notebooks/icsa2027_analysis.py notebooks/icsa2027_analysis.ipynb
"""
import re
import sys

import nbformat


def convert(src_path: str, dst_path: str) -> None:
    src = open(src_path, encoding='utf-8').read()
    nb = nbformat.v4.new_notebook()
    for cell in re.split(r'^# %%', src, flags=re.M)[1:]:
        head, _, body = cell.partition('\n')
        if '[markdown]' in head:
            lines = [l[2:] if l.startswith('# ') else l.lstrip('#') for l in body.strip().splitlines()]
            nb.cells.append(nbformat.v4.new_markdown_cell('\n'.join(lines)))
        else:
            nb.cells.append(nbformat.v4.new_code_cell(body.strip()))
    nb.metadata['kernelspec'] = {'name': 'python3', 'display_name': 'Python 3', 'language': 'python'}
    nbformat.write(nb, dst_path)


if __name__ == '__main__':
    convert(sys.argv[1], sys.argv[2])
