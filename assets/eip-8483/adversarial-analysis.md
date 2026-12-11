# EIP-8483: adversarial analysis of the registration fee

What an attacker can do to the registration queue, what it costs, and how the fee changes that.

## Assumptions

| | |
| - | - |
| Gas price | 1.1 gwei (0.1 gwei base fee + 1 gwei priority fee) |
| Attacker block share | 80% of the gas target |
| Drain rate after activation | 1,024 requests per block |
| Slot time | 12 s (300 blocks per hour) |
| Honest registrations | 1,000,000 |

Gas per request was measured with the execution-specs `t8n` tool on the constant-fee bytecode, with [EIP-8037](../../EIPS/eip-8037.md) state gas and the [EIP-7976](../../EIPS/eip-7976.md) calldata floor:

| | Gas | Of which state gas |
| - | -: | -: |
| Before activation (queue only grows) | 639,971 | 489,600 (5 new slots) |
| After activation (queue drains every block) | 153,096 | 0 (calldata floor binds) |
| After activation, first request of a block | 246,675 | 97,920 (queue tail slot) |

These are for a request with a zero `target_pubkey`, the cheapest one, which is what an attacker sends. A nonzero `target_pubkey` writes a sixth slot: 748,467 gas before activation and 160,947 after.

Calldata can be replayed as is: the contract does not deduplicate, and anyone can make a valid proof of possession for any BLS public key. So spam costs only gas and the fee.

## Attack: fill the queue before activation

Before activation nothing is dequeued. Spam queued ahead of honest requests is dequeued first once this EIP activates. Every 1,024 spam requests delay the honest requests behind them by one block. Spam cannot drop or reorder honest requests, and the consensus layer ignores it.

Cost to delay every later registration, by fee:

| Fee (ETH) | Cost per request (ETH) | 1 h delay (ETH) | 24 h delay (ETH) | 24 h delay at 10x cheaper gas (ETH) | Fees paid by honest registrations (ETH) |
| -: | -: | -: | -: | -: | -: |
| 0 | 0.000704 | 216 | 5,190 | 519 | 0 |
| 0.0001 | 0.000804 | 247 | 5,927 | 1,256 | 100 |
| 0.0002 | 0.000904 | 278 | 6,665 | 1,994 | 200 |
| **0.0005** | **0.001204** | **370** | **8,877** | **4,205** | **500** |
| 0.001 | 0.001704 | 523 | 12,563 | 7,892 | 1,000 |
| 0.002 | 0.002704 | 831 | 19,936 | 15,265 | 2,000 |

![Attack cost and honest cost by fee](./fee-tradeoff.svg)

- Each 0.0001 ETH of fee costs honest validators 100 ETH in total, and the attacker 737 ETH more per day of delay.
- At 1.1 gwei, gas alone already makes a day of delay cost about 5,200 ETH. The fee matters when gas is cheap: at 0.11 gwei, gas alone gives only 519 ETH per day, and a 0.0005 ETH fee raises that to 4,205 ETH.
- Honest registrations also pay gas: at least 704 ETH in total at 1.1 gwei, whatever the fee.

The attack takes time to set up, and it is visible on-chain the whole time. State gas is the bottleneck, at 489,600 per request:

| Gas target | Spam requests per block (80%) | Days of spam per day of delay |
| -: | -: | -: |
| 30M | 49 | 20.9 |
| 60M | 98 | 10.4 |
| 100M | 163 | 6.3 |
| 200M | 327 | 3.1 |

Each day of delay also leaves 36.9M storage slots (2.36 GB) in the contract, since dequeued slots are not cleared. The attacker pays for them in state gas.

A delay only matters if it pushes registrations past the fork that migrates to post-quantum signatures. If that fork comes months after activation, even a week of delay does not stop anyone from registering in time.

## After activation: no lasting backlog

A request costs at least 153,096 gas, so gas caps how many requests a block can add:

| Gas target | Requests per block at 80% of target | Requests per block at the gas limit (2x target) |
| -: | -: | -: |
| 30M | 157 | 392 |
| 60M | 314 | 784 |
| 100M | 523 | 1,306 |
| 200M | 1,045 | 2,613 |

The queue drains 1,024 per block. At 80% of the target, it can only grow above a gas target of about 196M. Full blocks can outpace the drain above a gas limit of about 157M, but each full block raises the base fee by 12.5%, so a burst stays short and its backlog drains right after.
