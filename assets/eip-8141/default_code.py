"""
The default code of EIP-8141, in one place.

This is a readable reference, not part of the EIP and not deployed anywhere.
Clients evaluate the default code natively. It runs for a frame whose target
has no code. It does two things for such an account:

  * approve a transaction that the account's ECDSA key signed, and
  * set code for the account, once. After that the account runs its own code
    and the default code no longer applies to it.

The names below that are not defined in this file (the frame and transaction
fields, `approve`, `has_claim`, the state accessors and the gas charges) are
provided by the protocol, as the EIP specifies them. The gas constants are
those of EIP-8298.
"""

# Constants

SECP256K1_VERIFIER = address(0x81A1)
SET_CODE_SELECTOR = b"\x01"
SET_CODE_DATA_LENGTH = 53  # selector (1) + source (20) + code hash (32)


def run_frame(tx, frame):
    account = frame.target if frame.target is not None else tx.sender

    if frame.mode == VERIFY:
        verify(tx, frame, account)
    elif frame.mode == PROOF:
        revert()  # an account without code is not a verifier
    elif (
        frame.mode == SENDER
        and account == tx.sender
        and frame.data[:1] == SET_CODE_SELECTOR
    ):
        set_code(tx, frame)
    else:
        return  # SENDER or DEFAULT: succeed, as a call to empty code does


def verify(tx, frame, account):
    """Approve the transaction if the ECDSA key behind the address signed it.

    The signature is in a proof frame, which the verifier already checked.
    This only tests that the matching claim is there."""
    scope = frame.flags & APPROVE_SCOPE_MASK
    if scope == APPROVE_SCOPE_NONE or frame.data != b"":
        revert()

    if not has_claim(SECP256K1_VERIFIER, pad32(account), compute_sig_hash(tx)):
        revert()

    approve(scope)


def set_code(tx, frame):
    """Give tx.sender the code of `source`, as SETCODEFROM of EIP-8298 does.

    Only the code hash is copied, no storage. The frame that follows must be a
    call to the account in the same atomic batch, so the new code can set
    itself up, for example store a key. If that call fails, this is undone."""
    if len(frame.data) != SET_CODE_DATA_LENGTH:
        revert()
    source = frame.data[1:21]
    code_hash = frame.data[21:53]  # the code the sender expects `source` to hold

    next_frame = frame_after(tx, frame)
    if (
        not frame.flags & ATOMIC_BATCH_FLAG
        or next_frame is None
        or next_frame.mode != SENDER
        or next_frame.target not in (None, tx.sender)
    ):
        revert()

    charge_gas(SETCODEFROM_SOURCE_GAS)
    add_accessed_address(source)

    if not is_valid_source(tx, source) or get_code_hash(source) != code_hash:
        revert()

    if not exists(tx.sender):
        charge_state_gas(STATE_BYTES_PER_NEW_ACCOUNT * CPSB)

    charge_gas(SETCODEFROM_CURRENT_ACCESS_GAS + SETCODEFROM_WRITE_GAS)
    set_code_hash(tx.sender, code_hash)  # recorded in the block-level access list


def is_valid_source(tx, source):
    """The source conditions of EIP-8298."""
    code = get_code(source)
    return (
        exists(source)
        and code != b""
        and not code.startswith(b"\xef")  # no delegations, no reserved code
        and not created_in_transaction(tx, source)
    )
