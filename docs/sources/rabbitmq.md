# RabbitMQ and pika source cards (M0.2a)
Fetched 2026-12-12. Page version shown: RabbitMQ docs "Version: 4.4" (the 4.3 pages were not separately fetched; the brief said 4.3, unverified for 4.3 specifically). pika page: "not the latest version" banner, no number shown.

## RMQ-1 quorum queues are always durable
claim: Quorum queues cannot be non-durable.
url: https://www.rabbitmq.com/docs/quorum-queues#transient-non-durable-queues
version: 4.4
fetched: 2026-12-12
quote: "Quorum queues are always durable per their assumed use cases."

## RMQ-2 delivery-limit default 20
claim: Poison-message protection: quorum queue delivery limit defaults to 20 from 4.0.
url: https://www.rabbitmq.com/docs/quorum-queues#poison-message-handling
version: 4.4
fetched: 2026-12-12
quote: "Starting with RabbitMQ 4.0, the delivery limit for quorum queues defaults to 20."

## RMQ-3 over-limit message dropped or dead-lettered
claim: A message over the delivery limit is dropped unless a DLX is configured, then it is dead-lettered. (Page also says from 4.3 the count rises only for genuine failures, not plain nack requeue: unverified wording, paraphrased by the fetch tool.)
url: https://www.rabbitmq.com/docs/quorum-queues#poison-message-handling
version: 4.4
fetched: 2026-12-12
quote: "the message will be dropped (removed) or dead-lettered (if a DLX is configured)"

## RMQ-4 at-least-once dead-lettering for quorum queues
claim: Quorum queues can dead-letter with at-least-once guarantees (default strategy is at-most-once; dead-letter-strategy key set in policy; key name was not quoted by the DLX page).
url: https://www.rabbitmq.com/docs/quorum-queues#dead-lettering
version: 4.4
fetched: 2026-12-12
quote: "Quorum queues support a safer form of dead-lettering that uses `at-least-once` guarantees"

## RMQ-5 at-least-once DLX uses publisher confirms
claim: At-least-once dead-lettering re-publishes with publisher confirms.
url: https://www.rabbitmq.com/docs/dlx#re-publishing-with-publisher-confirms
version: 4.4
fetched: 2026-12-12
quote: "Quorum queues support at-least-once dead-lettering where messages are re-published with publisher confirms"

## RMQ-6 DLX configuration
claim: A DLX is set by policy key dead-letter-exchange or queue argument x-dead-letter-exchange.
url: https://www.rabbitmq.com/docs/dlx#using-optional-queue-arguments
version: 4.4
fetched: 2026-12-12
quote: "To set the DLX for a queue, specify the optional `x-dead-letter-exchange` argument when declaring the queue."
also: https://www.rabbitmq.com/docs/dlx#using-policies quote: "To specify a DLX using policy, add the key "dead-letter-exchange" to a policy definition:"

## RMQ-7 delivery_limit is a dead-letter reason
claim: Exceeding the delivery limit dead-letters with reason delivery_limit.
url: https://www.rabbitmq.com/docs/dlx#effects
version: 4.4
fetched: 2026-12-12
quote: "`delivery_limit`: the message is returned more times than the limit"

## RMQ-8 publisher confirms
claim: Broker confirms a routable message after all target queues accepted it.
url: https://www.rabbitmq.com/docs/confirms#when-publishes-are-confirmed
version: 4.4
fetched: 2026-12-12
quote: "For routable messages, the `basic.ack` is sent when a message has been accepted by all the queues."

## RMQ-9 consumer ack multiple=true
claim: basic.ack with multiple=true acks every outstanding delivery tag up to and including the given one.
url: https://www.rabbitmq.com/docs/confirms#consumer-acks-multiple-parameter
version: 4.4
fetched: 2026-12-12
quote: "RabbitMQ will acknowledge all outstanding delivery tags up to and including the tag specified"

## RMQ-10 prefetch
claim: basic.qos prefetch caps unacknowledged deliveries per channel.
url: https://www.rabbitmq.com/docs/confirms#channel-qos-prefetch
version: 4.4
fetched: 2026-12-12
quote: "The value defines the max number of unacknowledged deliveries that are permitted on a channel."

## RMQ-11 redelivery on consumer loss
claim: Unacked messages are requeued when the channel closes, so consumers must tolerate duplicates (the page does not use the words "at-least-once").
url: https://www.rabbitmq.com/docs/confirms#automatic-requeueing
version: 4.4
fetched: 2026-12-12
quote: "any delivery (message) that was not acked is automatically requeued"

## RMQ-12 docker healthcheck commands
claim: CLI checks usable as a container healthcheck: ping, then check_running and check_local_alarms. The monitoring page has no /api/health/checks endpoint and no Docker section (checked https://www.rabbitmq.com/docs/monitoring only). Frequent CLI runs have overhead.
url: https://www.rabbitmq.com/docs/monitoring
version: 4.4
fetched: 2026-12-12
quote: "The most basic check ensures that the runtime is running and (indirectly) that CLI tools can authenticate with it."
also quote: "a check that makes sure that the runtime is running and the RabbitMQ application on it is not stopped or paused."

## PIKA-1 confirm_delivery
claim: BlockingChannel.confirm_delivery turns on confirm mode; with it publish raises NackError / UnroutableError.
url: https://pika.github.io/pika/latest/modules/adapters/blocking/#pika.adapters.blocking_connection.BlockingChannel.confirm_delivery
version: pika docs "latest" (banner: not latest; number not shown)
fetched: 2026-12-12
quote: "Turn on RabbitMQ-proprietary Confirm mode in the channel."
also quote (NackError): "raised when a message published in publisher-acknowledgements mode is Nack'ed by the broker"

## PIKA-2 basic_qos and basic_ack
claim: basic_qos(prefetch_count=N) sets a window in whole messages; basic_ack(multiple=True) acks up to and including the tag.
url: https://pika.github.io/pika/latest/modules/adapters/blocking/#pika.adapters.blocking_connection.BlockingChannel.basic_qos
version: as above
fetched: 2026-12-12
quote: "Specifies a prefetch window in terms of whole messages."
also quote (basic_ack multiple, truncated by tool, partial): "If set to True, the delivery tag is treated as "up to and including""

## Combination for at-least-once end to end
claim: Docs do not state a single "end to end" recipe. The pieces documented: durable quorum queue (RMQ-1), publisher confirms (RMQ-8, PIKA-1), manual consumer ack after the landing file is durable (RMQ-11 redelivery), poison handling with delivery-limit + DLX at-least-once (RMQ-2..5). Combined conclusion is our inference: unverified as a quoted statement.
url: https://www.rabbitmq.com/docs/confirms
version: 4.4
fetched: 2026-12-12
quote: "must be prepared to handle redeliveries" (paraphrased by fetch tool: unverified verbatim)

## RMQ-13 delivery limit can be disabled; crash returns count toward it
claim: `x-delivery-limit=-1` as a queue argument disables the quorum queue delivery limit (4.0+ default is 20). On 4.3 a message returned by a closed consumer connection increments its delivery count.
url: https://www.rabbitmq.com/docs/quorum-queues#poison-message-handling (rabbitmq.com returned 403 to curl; text read from the docs source https://raw.githubusercontent.com/rabbitmq/rabbitmq-website/main/docs/quorum-queues/index.md lines 692 and 1758)
version: docs main branch
fetched: 2026-12-12
quote: "The 3.13.x era behavior where there was no limit can be restored by setting `x-delivery-limit=-1`"
also quote: "The default delivery limit can be disabled by setting `x-delivery-limit=-1` as a queue argument"
probe (measured, rabbitmq:4.3-alpine, 2026-12-12): with limit 5, one message fetched without ack and its connection closed, repeated: the message was gone (dead-lettered) by the 7th fetch (M1.4 review). With -1: 8 such returns, the message stays, queue depth 1, DLQ 0 (`tests/integration/test_collector_live.py::test_crash_returns_never_dead_letter_a_valid_message`).
note: changing the argument on an existing queue fails with `PRECONDITION_FAILED - inequivalent arg 'x-delivery-limit'`; an existing `orders.events.q` must be drained and deleted before the new declaration.
