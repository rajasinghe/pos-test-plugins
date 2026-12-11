# Error scenarios

What to set through the `pos-host` MCP tools to make a terminal show each outcome. This is the table
from the host's README. Terminal codes are from the PAX payment apps tested so far; other apps may differ. The host
refuses combinations it doesn't support and says why.

| Terminal outcome | Set |
|---|---|
| Declined by the host (any code) | `responseCode`, for example `"05"`, `"51"`, `"55"`, `"91"` |
| Receive error after the terminal's timeout, then a reversal | `noResponse: true` |
| Receive error at once (E8), then a reversal | `dropConnection: true` |
| Receive error, then a late reply | `delaySeconds` longer than the terminal's receive timeout |
| Connect failure (E6) | `suspend_listener` for a few seconds. Whole host instance |
| Sale blocked by "reversal pending" (RP) | Leave a reversal pending (`noResponse` or `dropConnection` on a sale, matched to `0200` / `000000`), then `suspend_listener` and run the next sale: all reversal attempts are refused |
| Approved by the host, declined by the card (R2) | `issuerAuthData: "corrupt"` (or a hex value, `field55Hex`, `omitField55`) with match `0200` / `000000`. Inserted chip cards only; whether the card declines depends on the card |
| Reply can't be read, then a reversal | `corruptReply: "bitmap"` |
| Reply rejected for a wrong STAN, amount or TID | `corruptReply: "stan"`, `"amount"` or `"tid"`. At least one app tested stores **no** reversal for these |
| MAC error | `corruptReply: "mac"`. No effect while TLE is off, as it must be for this host |
| Settlement needs a batch upload | `rejectSettlement` (MCP: `reject_settlement`) |
| Only the sale fails, its reversal is approved | Any of the above with `match: { "mti": "0200", "processingCode": "000000" }` |
| Only the next message fails | Add `count: 1` |

**Targeting.** `match` takes `mti` and / or `processingCode`. Without it an override applies to
every message from the terminal, including reversals, echoes and settlement. A terminal can have
several general overrides with different matches; setting one with the same match replaces it. For
each message the **most specific matching override applies**: MTI and processing code, then MTI
only, then processing code only, then no match. MTI ranks above processing code because a reversal
(0400) carries the same F3 as the sale it reverses. Only one override applies to a message; they
are not combined. A settlement reject still applies to the settlement unless the chosen general
override declines it, drops it or gives no response.

**Counting.** `count: N` applies the override to the next N matching messages, then removes it (the
log says "used up" and the stream sends `override` events `counted` and `used`). Without `count`, it
lasts until it expires. A message is counted as soon as it arrives, before any delay, so two
terminals can't both use the last count.

**Combinations that are refused.** `dropConnection` with `responseCode` or `noResponse`;
`noResponse` with a `responseCode`; field 55 options or `corruptReply` with `noResponse` or
`dropConnection`; more than one of `issuerAuthData`, `omitField55` and `field55Hex`; field 55
options with any `responseCode` other than `"00"`; `match`, `count` or fault options on a
`rejectSettlement`.

**Field 55.** `issuerAuthData: "corrupt"` sends tag 91 with 8 random bytes and response code `00`,
so the card's issuer authentication fails. Some cards then decline at the second GENERATE AC, some
don't, and contactless cards usually don't ask at all. The CBC v2 app reads a fixed list of reply
fields and breaks on an F55 it doesn't expect. The profile never sends F55, so `omitField55` only
matters together with a profile that does.

**Suspending the listener** closes the listening socket, so new connections are refused at once,
and closes the connections already open. It affects every terminal on the host instance, because a
TID is only known after a message is read. It always resumes by itself when `seconds` run out (at
most `LISTENER_SUSPEND_MAX_SECONDS`); suspending again while suspended restarts the time. Behind
Docker's userland proxy or rootless Podman's port forwarding, the proxy accepts the connection and
then closes it, so the terminal may report a receive error instead of a connect error. Check this on
the real deployment. A terminal with a backup host configured tries it after a refused connect.


## ECR result codes

When `ecr.sh` started the transaction, its `result.responseCode` is a third check. In the SBC app's
fixed-length ECR interface:

| Outcome | ECR result |
|---|---|
| Approved | `00` |
| Declined by the host | the host's code, for example `05`, `51` |
| Receive error (no reply, dropped connection, unreadable reply) | `E8` |
| Connect failure | `E6` |
| Reversal pending blocks the sale | `RP` |
| Host approved, card declined | `R2` |
| No card presented in time | `TO` |
| Cancelled on the terminal | `CN` |
| Wrong password, or another error | `ER` |

Other apps with the same ECR module may map some outcomes differently; report what you see.
