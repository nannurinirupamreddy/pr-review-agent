from pr_review_agent.diff_parser import annotate_patch, parse_patch

PATCH = """@@ -10,4 +10,5 @@ def handler():
     a = 1
-    b = 2
+    b = 3
+    c = 4
     return a
\\ No newline at end of file"""


def test_parse_patch_numbers_new_file_lines():
    diff = parse_patch("x.py", PATCH)
    assert diff.added_lines == {11, 12}
    assert diff.context_lines == {10, 13}


def test_multiple_hunks():
    patch = "@@ -1,2 +1,2 @@\n-a\n+b\n c\n@@ -20,1 +20,2 @@\n x\n+y"
    diff = parse_patch("x.py", patch)
    assert diff.added_lines == {1, 21}


def test_annotate_patch_prefixes_line_numbers_and_hides_removed_numbers():
    text = annotate_patch(PATCH)
    assert "   11: +    b = 3" in text
    assert "   12: +    c = 4" in text
    assert "-    b = 2" in text
    assert "No newline" not in text
