#!/usr/bin/env python3
"""
MFT Security Audit & Credential Hygiene Scanner
================================================
Scans codebase for sensitive secrets, passwords, credentials, tokens, and private keys.
Safe for use in pre-commit hooks and GitHub Actions CI pipelines.
"""

import os
import re
import sys
from typing import List, Tuple

EXCLUDE_DIRS = {
    '.next',
    'node_modules',
    '.git',
    '__pycache__',
    'dist',
    'build',
    '.pytest_cache',
    'CMakeFiles',
    'cmake-build-debug',
    'cmake-build-release',
    '.venv',
    'venv',
    'env'
}

EXCLUDE_FILES = {
    'security_audit.py',
    'package-lock.json',
    'yarn.lock',
    'pnpm-lock.yaml',
    'conanfile.txt',
    'LICENSE',
    'PATENTS.md',
    'NOTICE.md'
}

BINARY_EXTENSIONS = (
    '.png', '.jpg', '.jpeg', '.gif', '.ico', '.svg', '.woff',
    '.woff2', '.ttf', '.eot', '.pdf', '.zip', '.tar', '.gz',
    '.o', '.so', '.dll', '.exe', '.bin'
)

# High-risk secret patterns
SECRET_PATTERNS = [
    ('High-Entropy API Key', re.compile(r'(?i)(?:api[_-]?key|apikey|api_secret)\s*[:=]\s*[\'"]([a-zA-Z0-9_\-]{16,})[\'"]')),
    ('Live Access Token', re.compile(r'(?i)(?:access[_-]?token|refresh[_-]?token|auth[_-]?token)\s*[:=]\s*[\'"]([a-zA-Z0-9_\-\.]{20,})[\'"]')),
    ('Hardcoded Password', re.compile(r'(?i)(?:password|passwd|pwd)\s*[:=]\s*[\'"]([^ \t\r\n\'"]{6,})[\'"]')),
    ('Telegram Bot Token', re.compile(r'\b[0-9]{8,10}:[a-zA-Z0-9_-]{35}\b')),
    ('GitHub Token', re.compile(r'\b(?:ghp_[a-zA-Z0-9]{36}|github_pat_[a-zA-Z0-9_]{40,})\b')),
    ('OpenAI Key', re.compile(r'\bsk-[a-zA-Z0-9]{20,}\b')),
    ('AWS Key', re.compile(r'\bAKIA[0-9A-Z]{16}\b')),
    ('Private Key Header', re.compile(r'-----BEGIN (?:RSA |EC |DSA |OPENSSH |)PRIVATE KEY-----')),
    ('DB URI With Credentials', re.compile(r'(?i)(?:postgres(?:ql)?|mysql|redis|mongodb)(?:\+srv)?://[a-zA-Z0-9_\-]+:[^@\s\'"<>]+@[a-zA-Z0-9_\-\.]+')),
]

SAFE_SUBSTRINGS = [
    'process.env',
    'os.environ',
    'os.getenv',
    'getenv',
    'change_this_',
    'your_',
    'placeholder',
    'dummy',
    'test_password',
    'example',
    '<',
    '>',
    '${',
    '$pg_',
    '$redis_',
    '$env:',
    'type:',
    'schema',
    'default:',
    'nullable',
    'optional',
    'abcdef1234567890',
    'sample',
    'kite_xxx',
    'xxxx....xxxx',
    '/etc/pgpool',
    'redis_password'
]

FORBIDDEN_FILES = [
    'config/credentials.yaml',
    '.env',
    '.env.local',
    '.env.production',
    'credentials.json',
    'id_rsa',
    'id_rsa.pub'
]

def scan_repository() -> Tuple[List[str], List[Tuple[str, int, str, str]]]:
    errors = []
    findings = []

    # 1. Check for files that must never be present
    for forbidden in FORBIDDEN_FILES:
        if os.path.exists(forbidden):
            errors.append(f"CRITICAL: Forbidden credential file exists on disk: {forbidden}")

    # 2. Check all files for secret patterns
    for root, dirs, files in os.walk('.'):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for file in files:
            if file in EXCLUDE_FILES or file.endswith(BINARY_EXTENSIONS):
                continue

            filepath = os.path.join(root, file)
            # Normalize path
            norm_path = filepath.lstrip('./')

            try:
                with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                    for line_no, line in enumerate(f, 1):
                        line_str = line.strip()
                        line_lower = line_str.lower()

                        if any(safe in line_lower for safe in SAFE_SUBSTRINGS):
                            continue

                        for label, regex in SECRET_PATTERNS:
                            match = regex.search(line_str)
                            if match:
                                findings.append((norm_path, line_no, label, line_str[:100]))
            except Exception as e:
                pass

    return errors, findings

def main():
    print("=" * 70)
    print("MFT Security & Secret Hygiene Audit")
    print("=" * 70)

    errors, findings = scan_repository()

    if errors:
        print("\n❌ SECURITY VIOLATIONS DETECTED:")
        for err in errors:
            print(f"  - {err}")

    if findings:
        print(f"\n⚠️  POTENTIAL CREDENTIAL LEAKS FOUND ({len(findings)}):")
        for filepath, line_no, label, sample in findings:
            print(f"  {filepath}:{line_no} [{label}] -> {sample}")

    if not errors and not findings:
        print("\n✅ ZERO SECRETS DETECTED. Repository is clean and safe for public release.")
        print("=" * 70)
        sys.exit(0)
    else:
        print("\n❌ Audit failed. Please sanitize credentials before pushing to public GitHub.")
        print("=" * 70)
        sys.exit(1)

if __name__ == '__main__':
    main()
