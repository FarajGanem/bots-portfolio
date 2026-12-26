import pytest

from review_bot.diff import parse_diff
from review_bot.evaluate import make_diff
from review_bot.rules import check, mask


def titles(code, path="app.py", before=""):
    (file,) = parse_diff(make_diff(path, before, code))
    return [f.title for f in check(file, code)]


@pytest.mark.parametrize(
    ("code", "word"),
    [
        ("eval(text)\n", "eval"),
        ("subprocess.run(f'ls {x}', shell=True)\n", "Shell"),
        ("requests.get(url, verify=False, timeout=5)\n", "Certificate"),
        ("requests.get(url)\n", "timeout"),
        ("yaml.load(text)\n", "YAML"),
        ("pickle.loads(data)\n", "pickle"),
        ("db.execute(f'SELECT * FROM t WHERE id = {x}')\n", "SQL"),
        ("db.execute('SELECT * FROM t WHERE id = %s' % x)\n", "SQL"),
        ("db.execute('DELETE FROM t WHERE id = ' + x)\n", "SQL"),
        ("q = 'UPDATE t SET a = {}'.format(x)\n", "SQL"),
        ("try:\n    go()\nexcept:\n    pass\n", "hidden"),
        ("def f(x, *, y={}):\n    pass\n", "shared"),
        ("for a in items:\n    items.remove(a)\n", "read"),
        ("breakpoint()\n", "breakpoint"),
        ("def f(:\n", "Syntax"),
        ("<<<<<<< HEAD\n", "merge"),
        ("KEY = 'AKIAIOSFODNN7ABCDEFG'\n", "Secret"),
        ("password = 'hG7kQ2vLp9XzR4mT'\n", "Secret"),
    ],
)
def test_problems_are_found(code, word):
    assert any(word in t for t in titles(code)), titles(code)


@pytest.mark.parametrize(
    "code",
    [
        "HELP = 'never call eval(x) or requests.get(url, verify=False)'\n",
        "# eval(text)\n",
        "eval('1 + 1')\n",
        "model.eval()\n",
        "subprocess.run(['ls', x])\n",
        "subprocess.run('ls | wc', shell=True)\n",
        "requests.get(url, timeout=5)\n",
        "requests.get(url, **options)\n",
        "yaml.load(text, Loader=yaml.SafeLoader)\n",
        "db.execute('SELECT * FROM t WHERE id = ?', (x,))\n",
        "db.execute(f'SELECT {COLUMNS} FROM t')\n",
        "print(f'Update {x} set')\n",
        "try:\n    go()\nexcept KeyError:\n    pass\n",
        "def f(x=()):\n    pass\n",
        "for a in list(items):\n    items.remove(a)\n",
        "password = 'your-password-goes-here'\n",
        "password = os.environ['SHOP_PASSWORD_FOR_PAYMENT']\n",
        "token_url = 'aaaaaaaaaaaaaaaaaaaaaaaa'\n",
    ],
)
def test_harmless_code_is_left_alone(code):
    assert titles(code) == []


def test_javascript():
    code = "it.only('a', () => {\n  debugger;\n});\n"
    assert len(titles(code, "a.test.js")) == 2
    assert titles("// a debugger; helps\nlet only = it.only;\n", "a.js") == []


def test_only_changed_lines_count():
    old = "eval(a)\n"
    assert titles(old + "x = 1\n", before=old) == []


def test_headings_in_markdown_are_not_conflicts():
    assert titles("Title\n=======\n", "README.md") == []


def test_secrets_are_masked():
    line = "password = 'hG7kQ2vLp9XzR4mT'"
    assert mask(line) == "password = '[hidden]'"
    (file,) = parse_diff(make_diff("a.py", "", line + "\n"))
    assert "hG7k" not in str(check(file))
