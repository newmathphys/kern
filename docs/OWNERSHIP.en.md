# KERN — OWNERSHIP & PROVENANCE

**Author:** Vital Kalinousky
**Year:** 2026
**Licence:** MIT (see [LICENSE](../LICENSE))

> Russian original: [`OWNERSHIP.md`](OWNERSHIP.md).

---

## Three independent mechanisms that pin down authorship

### 1. A hidden token in the binary (comptime)

The author's token (`src/owner.zig`, `OWNER_TOKEN`) is **physically embedded** into the `.rodata`
section of the finished binary. It takes no part in the logic but is present in the body of the file —
removing it without breaking the binary is practically impossible.

**Checking for a stolen binary:**
```bash
strings zig-out/bin/kernc | grep ed53cd2f1ca8ffb8c9ba3e488f116de4134b9fa3b5afa90e1a040fffde9eefaa
# -> found (1 occurrence)
```

| What | Value |
|:--|:--|
| Token (hex) | `ed53cd2f1ca8ffb8c9ba3e488f116de4134b9fa3b5afa90e1a040fffde9eefaa` |
| Token (base64) | `7VPNLxyo/7jJuj5IjxFt5BNLn6O1r6kOGgQP/96e76o` |

### 2. A key-lock (Ed25519, asymmetric signature)

The author's public key is hard-coded as a constant; the phrase "I am the creator of KERN" is signed
with the private key.

* **Public key (in the code):** `81e230f74fe0aa81ee011a430a1ae537d4b8f7b603d62a8c6ff2f2d45ddd6ec3`
* **Private key:** held only by the author (NOT in the repository).

**Proving authorship in a dispute:** the author publicly signs ANY new phrase (for example the current
date and the opponent's name) with the private key; the embedded public key validates the signature.
Since only the author holds the private key, this proves authorship mathematically.

Checking inside the binary:
```bash
zig-out/bin/kernc --version
# Ownership key-lock: ВАЛИДЕН
```

### 3. A git canary (a mark in immutable history)

The file `formal/.canary` was committed and then deleted. It is absent from the current code, but it
**stayed in git history forever**:

```
0ec5a44 AUTHORSHIP CANARY: фиксация авторства Vital Kalinousky (токен в истории git)
858753a Удаление canary-файла (остаётся в неизменяемой истории git как доказательство авторства)
```

Anyone who copies the repository and erases the author's name carries that history with them.

---

## Anchor points (for publication or blockchain timestamping)

| Metric | Value |
|:--|:--|
| SHA-256 of the repository contents | `919fcddd662f2d427340ded18b2fbe5ea4b2e5640e4e3ca8f812e84966f39457` |
| The first commit (the reference point) | `9b6ac0566ce64d8532e180b282b97bbfaeffdc6b` (2026-10-10 09:36) |
| HEAD (at the moment of anchoring) | `858753a84574a89e1b6332b9aadf5914c3859f9e` |

**What to do with the hash (external timestamping):**
1. Publish `919fcddd...` in a blog post/X/Habr with the date — the reference point of authorship.
2. Or send it to a blockchain (Bitcoin `OP_RETURN` / Ethereum) — a timestamp courts recognise.

---

## Commit signing

All commits are signed with an SSH Ed25519 key (`gpg.format=ssh`):
```
Good "git" signature for Vital Kalinousky with ED25519 key
```
For the green **Verified** badge on GitHub, upload the public key: `~/.ssh/id_ed25519.pub`
(Settings → SSH and GPG keys → New SSH key → **Signing Key**).

---

## What is NOT done (honestly)

* **A hardware root of trust (TPM/SGX/Nitro)** — there is no hardware. The crypto pipeline exists
  (`src/attest.zig`, Ed25519), but the enclave is not emulated.
* **A blockchain transaction** — requires a network and funds; the hash is prepared.
* **Publication on GitHub** — requires a token/authentication (not available in the environment).
