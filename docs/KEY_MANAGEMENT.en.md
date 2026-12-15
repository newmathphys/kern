# KEY MANAGEMENT

> The owner key is the only thing that distinguishes "our attestation" from "any attestation". This
> document records how the key is created, where it is stored, how it is verified, and what happens on
> loss or compromise.

> Russian original: [`KEY_MANAGEMENT.md`](KEY_MANAGEMENT.md).

## 1. What is signed

| Artefact | Tool | Signature file |
|:--|:--|:--|
| The release attestation (in-toto/SLSA v1) | `make seal` → `openssl pkeyutl -sign -rawin` | `kern.intoto.sig` (hex) |
| A `.kimg` certificate | `kernc attest sign` (`src/attest.zig`, Ed25519) | inside the `.kimg` |

## 2. The keys

| | Path | In the repository? |
|:--|:--|:--|
| Private | `~/.kern_owner_private.pem` (overridable via `KERN_OWNER_KEY`) | **no, and it must never be** |
| Public | `docs/keys/kern-owner.pub` | **yes** (that is what makes verification possible) |

**The fingerprint (`kid`)** — SHA-256 of the DER SubjectPublicKeyInfo:

```
sha256:6da3e85ea51579db01379e8442675530fca39f3ebc7a8153f66a9d314ee1360f
```

It is written into `predicate.runDetails.builder.kid` of the attestation and must match the
fingerprint of the file from the repository. Otherwise the signature could have been made by **any**
key.

## 3. Generation (if there is no key)

```bash
openssl genpkey -algorithm ED25519 -out ~/.kern_owner_private.pem
chmod 600 ~/.kern_owner_private.pem
openssl pkey -in ~/.kern_owner_private.pem -pubout -out docs/keys/kern-owner.pub
```

After generating: update the fingerprint in `README.md`, `README.ru.md`,
`ATTESTATION_PASSPORT.{md,en.md}`, `docs/index.html`, then run `make sync`.

## 4. Backup

- A copy of the private key — **offline** (encrypted media), at least two.
- The key never reaches the repository, CI secrets or correspondence: `make secrets-check` catches PEM
  blocks in tracked files.
- The passphrase (if used) is stored **separately** from the key.

## 5. Rotation

1. Generate a new key → a new `kid`.
2. `make seal` (the attestation is signed with the new key).
3. Publish the new fingerprint; move the old one to the "Revoked" section below.
4. Historical artefacts do **not** need a rebuild: old signatures stay valid for old keys as long as
   their fingerprints are published.

## 6. Revocation

| Date | `kid` | Reason | What the verifier must do |
|:--|:--|:--|:--|
| — | — | — | — |

The verifier must compare the `kid` from the attestation with the list above **and** with the file
`docs/keys/kern-owner.pub`. If the `kid` is in the revoked list, the attestation is invalid regardless
of how correct the signature is.

## 7. What a signature proves and what it does not

| Proves | Does NOT prove |
|:--|:--|
| the file was not changed after signing | that the build was made by an honest builder |
| the signature was made by the owner of the key with this `kid` | that the owner is not compromised |
| the link "artefact ↔ `tree_sha256` ↔ `attests_commit`" | byte-identity of the local and CI builds |
| — | existence in time (there is no transparency log) |

The signature is **ours** (the owner's Ed25519). A third-party builder and Rekor are backlog
(`docs/PLAN_v2.5.3.md` §15).

## 8. Verification

```bash
make verify-attestation      # only the public key from the repository
python3 tools/verify_attestation.py --json   # machine-readable
```

What is checked: the signature, the `kid`, `attests_commit` ∈ {HEAD, HEAD~1}, `dirtyTree`, the sha256
of the artefact (if it was downloaded). A missing `kern.intoto.sig` is a **failure**.
