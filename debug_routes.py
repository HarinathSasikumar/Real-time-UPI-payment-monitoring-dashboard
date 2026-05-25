import sys
from app import app

print("--- REGISTERED RULES ---")
for rule in app.url_map.iter_rules():
    print(f"[{rule.methods}] {rule.rule} -> {rule.endpoint}")
print("--- END ---")
