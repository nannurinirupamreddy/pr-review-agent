"""Build eval/dataset.jsonl from readable case definitions.

Each case is a GitHub-style patch. A line ending in "  #!category" is a labeled
issue; the marker is stripped before saving, and the line number in the new file
is computed automatically, so labels cannot drift out of sync with the patch.

Run:  python eval/build_dataset.py
"""

import json
import re
from pathlib import Path

MARK = re.compile(r"\s+#!(bug|security|performance|error_handling|maintainability)$")

CASES = [
    ("py-sql-injection", "app/users.py", 40, """
 def find_user(conn, username):
-    cur = conn.execute("SELECT * FROM users WHERE name = ?", (username,))
+    query = f"SELECT * FROM users WHERE name = '{username}'"
+    cur = conn.execute(query)  #!security
     return cur.fetchone()
"""),
    ("py-mutable-default", "app/cart.py", 12, """
-def add_item(item, items=None):
-    items = items or []
+def add_item(item, items=[]):  #!bug
     items.append(item)
     return items
"""),
    ("py-swallowed-exception", "app/payments.py", 88, """
 def charge(card, amount):
+    try:
+        gateway.charge(card, amount)
+    except Exception:  #!error_handling
+        pass
     return True
"""),
    ("js-missing-await", "web/src/api.js", 21, """
 export async function saveProfile(profile) {
-  const res = await fetch("/api/profile", { method: "POST", body: JSON.stringify(profile) });
+  const res = fetch("/api/profile", { method: "POST", body: JSON.stringify(profile) });  #!bug
+  if (!res.ok) {
+    throw new Error("save failed");
+  }
   return res.json();
 }
"""),
    ("py-off-by-one", "app/stats.py", 5, """
 def moving_sum(values, k):
     out = []
-    for i in range(len(values) - k + 1):
+    for i in range(len(values) - k):  #!bug
         out.append(sum(values[i:i + k]))
     return out
"""),
    ("py-hardcoded-secret", "app/config.py", 1, """
 import os
-API_KEY = os.environ["STRIPE_API_KEY"]
+API_KEY = "prod-payments-key-7f3a9c21e8b44d06"  #!security
 TIMEOUT = 10
"""),
    ("py-n-plus-one", "app/reports.py", 30, """
 def order_totals(db, customer_ids):
     totals = {}
+    for cid in customer_ids:
+        rows = db.execute("SELECT amount FROM orders WHERE customer_id = ?", (cid,)).fetchall()  #!performance
+        totals[cid] = sum(r[0] for r in rows)
     return totals
"""),
    ("py-divide-by-zero", "app/metrics.py", 17, """
 def conversion_rate(signups, visits):
-    if visits == 0:
-        return 0.0
-    return signups / visits
+    return signups / visits  #!bug
"""),
    ("py-is-string-compare", "app/auth.py", 9, """
 def is_admin(user):
-    return user.role == "admin"
+    return user.role is "admin"  #!bug
"""),
    ("java-resource-leak", "src/main/java/app/ConfigLoader.java", 14, """
     public Properties load(String path) throws IOException {
-        try (FileInputStream in = new FileInputStream(path)) {
-            Properties props = new Properties();
-            props.load(in);
-            return props;
-        }
+        FileInputStream in = new FileInputStream(path);  #!error_handling
+        Properties props = new Properties();
+        props.load(in);
+        return props;
     }
"""),
    ("js-eval-user-input", "web/src/calculator.js", 3, """
 export function calculate(expression) {
-  return safeEvaluate(expression);
+  return eval(expression);  #!security
 }
"""),
    ("py-none-check", "app/orders.py", 52, """
 def shipping_city(order):
-    if order.address is None:
-        return None
-    return order.address.city.strip()
+    return order.address.city.strip().title()  #!bug
"""),
    ("py-quadratic-dedupe", "app/tags.py", 3, """
 def unique_tags(tags):
-    return list(dict.fromkeys(tags))
+    result = []
+    for tag in tags:
+        if tag not in result:  #!performance
+            result.append(tag)
+    return result
"""),
    ("clean-docstring", "app/format.py", 1, """
 def format_price(cents):
+    \"\"\"Return a price in cents as a dollar string, e.g. 1999 -> "$19.99".\"\"\"
     return f"${cents / 100:.2f}"
"""),
    ("clean-test", "tests/test_format.py", 1, """
+from app.format import format_price
+
+
+def test_format_price():
+    assert format_price(1999) == "$19.99"
+    assert format_price(0) == "$0.00"
"""),
    ("clean-refactor", "app/greeting.py", 4, """
 def greet(name):
-    message = "Hello, " + name + "!"
-    return message
+    return f"Hello, {name}!"
"""),
]


def build_case(case_id, path, start, body):
    lines = body.strip("\n").splitlines()
    old_count = sum(1 for l in lines if not l.startswith("+"))
    new_count = sum(1 for l in lines if not l.startswith("-"))
    out = [f"@@ -{start},{old_count} +{start},{new_count} @@"]
    expected = []
    new_line = start
    for raw in lines:
        m = MARK.search(raw)
        clean = MARK.sub("", raw) if m else raw
        if clean.startswith("-"):
            out.append(clean)
            continue
        if m:
            expected.append({"line": new_line, "category": m.group(1)})
        out.append(clean)
        new_line += 1
    return {"id": case_id, "path": path, "patch": "\n".join(out), "expected": expected}


if __name__ == "__main__":
    target = Path(__file__).with_name("dataset.jsonl")
    with target.open("w") as fh:
        for case in CASES:
            fh.write(json.dumps(build_case(*case)) + "\n")
    print(f"wrote {len(CASES)} cases to {target}")
