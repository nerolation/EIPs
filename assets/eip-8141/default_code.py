"""
The default code of EIP-8141, in one place.

This is a readable reference, not part of the EIP and not deployed anywhere.
Clients evaluate the default code natively. It runs for

  * a frame whose target has no code, or is a keyed account, and
  * a call that reaches a keyed account.

A keyed account is an account that has set a key. Its code is
DEFAULT_CODE_INDICATOR and its key ID is stored at KEY_SLOT.

The names below that are not defined in this file (the frame and transaction
fields, `approve`, `has_claim`, `proof_frames`, `resolve_claim`, the state
accessors and the gas charges) are provided by the protocol, as the EIP
specifies them.
"""

# Constants

SECP256K1_VERIFIER = address(0x81A1)
DEFAULT_ACCOUNT = address(0x8141)
DEFAULT_CODE_INDICATOR = bytes.fromhex("ef0101") + DEFAULT_ACCOUNT  # 23 bytes
KEY_SLOT = keccak256(b"eip8141.key") - 1
SET_KEY_SELECTOR = b"\x01"

ON_ERC721_RECEIVED = bytes.fromhex("150b7a02")
ON_ERC1155_RECEIVED = bytes.fromhex("f23a6e61")
ON_ERC1155_BATCH_RECEIVED = bytes.fromhex("bc197c81")
IS_VALID_SIGNATURE = bytes.fromhex("1626ba7e")  # ERC-1271, also its magic value
SUPPORTS_INTERFACE = bytes.fromhex("01ffc9a7")  # ERC-165
ERC1155_RECEIVER_INTERFACE = bytes.fromhex("4e2312e0")
INVALID = bytes.fromhex("ffffffff")


# Shared helper


def proves(tx, key_id):
    """True if a proof frame of `tx` is a signature of this transaction by the
    key behind `key_id`. The verifier already checked the signature when the
    proof frame ran. This only looks for the matching claim."""
    sig_hash = compute_sig_hash(tx)
    for frame in proof_frames(tx):
        key, msg, _proof = resolve_claim(frame, sig_hash)
        if keccak256(pad32(frame.target) + key) == key_id and msg == sig_hash:
            return True
    return False


# 1. Frames


def run_frame(tx, frame):
    account = frame.target if frame.target is not None else tx.sender

    if frame.mode == VERIFY:
        verify(tx, frame, account)
    elif frame.mode == PROOF:
        revert()  # an account without code is not a verifier
    elif (
        frame.mode == SENDER
        and account == tx.sender
        and frame.data[:1] == SET_KEY_SELECTOR
    ):
        set_key(tx, frame)
    else:
        return  # SENDER or DEFAULT: succeed, as a call to empty code does


def verify(tx, frame, account):
    """Approve the transaction if the account's key signed it."""
    scope = frame.flags & APPROVE_SCOPE_MASK
    if scope == APPROVE_SCOPE_NONE or frame.data != b"":
        revert()

    if get_code(account) == b"":
        # Not keyed yet: the key is the ECDSA key behind the address.
        if not has_claim(SECP256K1_VERIFIER, pad32(account), compute_sig_hash(tx)):
            revert()
    else:
        # Keyed: the key is the one behind the stored key ID.
        key_id = sload(account, KEY_SLOT)  # charged as a warm or cold storage access
        if not proves(tx, key_id):
            revert()

    approve(scope)


def set_key(tx, frame):
    """Set or replace the key of tx.sender. The first call turns ECDSA off."""
    if len(frame.data) != 33:
        revert()
    key_id = frame.data[1:33]  # keccak256(verifier || key)

    # Proof of possession: the new key must have signed this transaction.
    if not proves(tx, key_id):
        revert()

    if get_code(tx.sender) == b"":
        if not exists(tx.sender):
            charge_state_gas(STATE_BYTES_PER_NEW_ACCOUNT * CPSB)
        charge_state_gas(len(DEFAULT_CODE_INDICATOR) * CPSB)
        set_code(tx.sender, DEFAULT_CODE_INDICATOR)

    sstore(tx.sender, KEY_SLOT, key_id)  # charged as an SSTORE


# 2. Calls to a keyed account


def run_call(tx, account, calldata):
    """Answer what contracts ask of an account that has code. Anything else
    succeeds and returns nothing. `calldata` reads as zeros past its end."""
    if len(calldata) < 4:
        return b""
    selector = calldata[0:4]

    if selector in (ON_ERC721_RECEIVED, ON_ERC1155_RECEIVED, ON_ERC1155_BATCH_RECEIVED):
        return selector + bytes(28)

    if selector == IS_VALID_SIGNATURE:
        return is_valid_signature(tx, account, calldata)

    if selector == SUPPORTS_INTERFACE:
        supported = calldata[4:8] in (SUPPORTS_INTERFACE, ERC1155_RECEIVER_INTERFACE)
        return int(supported).to_bytes(32, "big")

    return b""


def is_valid_signature(tx, account, calldata):
    """isValidSignature(bytes32 hash, bytes signature) of ERC-1271.

    `signature` is `verifier || key`, 64 bytes. The signature itself is not
    passed in. It is in a proof frame of the same transaction, with `hash` as
    its message. Outside a frame transaction no claim is proven."""
    hash = calldata[4:36]
    start = (4 + int.from_bytes(calldata[36:68], "big")) % 2**256
    length = int.from_bytes(calldata[start : start + 32], "big")
    verifier = calldata[start + 32 : start + 64]
    key = calldata[start + 64 : start + 96]

    key_id = sload(account, KEY_SLOT)  # charged as a warm or cold storage access

    if length == 64 and keccak256(verifier + key) == key_id and has_claim(verifier, key, hash):
        return IS_VALID_SIGNATURE + bytes(28)
    return INVALID + bytes(28)
