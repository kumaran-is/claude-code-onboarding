# NestJS Messaging — RabbitMQ for Reliable Messaging

Reliable messaging patterns using RabbitMQ (AMQP) for cross-service communication.

## RabbitMQ — Reliable Messaging

### Module Configuration

```typescript
/**
 * RabbitMQ Messaging Module
 *
 * Use this module when you need:
 * - Guaranteed message delivery with ACKs
 * - Complex routing patterns (fanout, topic, headers)
 * - Cross-language microservices communication
 * - RPC-style request/response patterns
 * - Mission-critical messaging with DLQs
 */

import { Module, Logger, OnModuleInit } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { RabbitMQModule as GolevelupRabbitMQ } from '@golevelup/nestjs-rabbitmq';

// Exchange names for different routing patterns
export const EXCHANGES = {
  DIRECT: 'app.direct',
  TOPIC: 'app.topic',
  FANOUT: 'app.fanout',
  DEAD_LETTER: 'app.dlx',
} as const;

// Queue names
export const QUEUES = {
  EMAIL: 'email.queue',
  NOTIFICATIONS: 'notifications.queue',
  WEBHOOKS: 'webhooks.queue',
  DEAD_LETTER: 'dead-letter.queue',
} as const;

// Routing keys for topic exchange
export const ROUTING_KEYS = {
  EMAIL_SEND: 'email.send',
  NOTIFICATION_PUSH: 'notification.push',
  NOTIFICATION_SMS: 'notification.sms',
  NOTIFICATION_IN_APP: 'notification.in-app',
  WEBHOOK_OUTGOING: 'webhook.outgoing',
} as const;

@Module({
  imports: [
    GolevelupRabbitMQ.forRootAsync(GolevelupRabbitMQ, {
      inject: [ConfigService],
      useFactory: (config: ConfigService) => ({
        uri: config.getOrThrow<string>('RABBITMQ_URI'),
        connectionInitOptions: {
          wait: true,
          timeout: 30000,
        },
        connectionManagerOptions: {
          heartbeatIntervalInSeconds: 30,
          reconnectTimeInSeconds: 5,
        },
        exchanges: [
          { name: EXCHANGES.DIRECT, type: 'direct', options: { durable: true } },
          { name: EXCHANGES.TOPIC, type: 'topic', options: { durable: true } },
          { name: EXCHANGES.FANOUT, type: 'fanout', options: { durable: true } },
          { name: EXCHANGES.DEAD_LETTER, type: 'direct', options: { durable: true } },
        ],
        queues: [
          {
            name: QUEUES.EMAIL,
            options: {
              durable: true,
              arguments: {
                'x-dead-letter-exchange': EXCHANGES.DEAD_LETTER,
                'x-dead-letter-routing-key': QUEUES.DEAD_LETTER,
              },
            },
          },
          {
            name: QUEUES.NOTIFICATIONS,
            exchange: EXCHANGES.TOPIC,
            routingKey: 'notification.*',
            options: {
              durable: true,
              arguments: {
                'x-dead-letter-exchange': EXCHANGES.DEAD_LETTER,
                'x-dead-letter-routing-key': QUEUES.DEAD_LETTER,
              },
            },
          },
          {
            name: QUEUES.WEBHOOKS,
            options: {
              durable: true,
              arguments: {
                'x-dead-letter-exchange': EXCHANGES.DEAD_LETTER,
                'x-dead-letter-routing-key': QUEUES.DEAD_LETTER,
              },
            },
          },
          {
            name: QUEUES.DEAD_LETTER,
            // Without this binding the dead-letter exchange has nowhere to route and drops the message
            exchange: EXCHANGES.DEAD_LETTER,
            routingKey: QUEUES.DEAD_LETTER,
            options: { durable: true },
          },
        ],
        enableControllerDiscovery: true,
        prefetchCount: 10,
      }),
    }),
  ],
  exports: [GolevelupRabbitMQ],
})
export class RabbitMQModule implements OnModuleInit {
  private readonly logger = new Logger(RabbitMQModule.name);

  onModuleInit(): void {
    this.logger.log('RabbitMQ Module initialized');
    this.logger.log(`Exchanges: ${Object.values(EXCHANGES).join(', ')}`);
    this.logger.log(`Queues: ${Object.values(QUEUES).join(', ')}`);
  }
}
```

### Publisher Service

```typescript
/**
 * RabbitMQ Publisher Service
 *
 * Single orchestrator for publishing messages to RabbitMQ.
 * Supports direct, topic, and fanout exchange patterns.
 */

import { Injectable, Logger } from '@nestjs/common';
import { AmqpConnection } from '@golevelup/nestjs-rabbitmq';
import { EXCHANGES, ROUTING_KEYS } from '../rabbitmq.module.js';
import { getCorrelationId } from '../../../../common/context/request-context.service.js';

export interface PublishOptions {
  correlationId?: string;
  replyTo?: string;
  expiration?: string;
  priority?: number;
  persistent?: boolean;
  headers?: Record<string, string>;
}

@Injectable()
export class RabbitMQPublisherService {
  private readonly logger = new Logger(RabbitMQPublisherService.name);

  constructor(private readonly amqpConnection: AmqpConnection) {}

  /**
   * Publish to direct exchange (point-to-point)
   */
  async publishDirect<T>(
    routingKey: string,
    message: T,
    options?: PublishOptions
  ): Promise<void> {
    await this.publish(EXCHANGES.DIRECT, routingKey, message, options);
  }

  /**
   * Publish to topic exchange (pattern-based routing)
   */
  async publishTopic<T>(
    routingKey: string,
    message: T,
    options?: PublishOptions
  ): Promise<void> {
    await this.publish(EXCHANGES.TOPIC, routingKey, message, options);
  }

  /**
   * Publish to fanout exchange (broadcast to all)
   */
  async broadcast<T>(message: T, options?: PublishOptions): Promise<void> {
    await this.publish(EXCHANGES.FANOUT, '', message, options);
  }

  /**
   * RPC-style request/response
   */
  async request<TRequest, TResponse>(
    routingKey: string,
    message: TRequest,
    timeout = 30000
  ): Promise<TResponse> {
    const correlationId = getCorrelationId() ?? crypto.randomUUID();

    this.logger.debug(`RPC request: ${routingKey} - correlationId: ${correlationId}`);

    const response = await this.amqpConnection.request<TResponse>({
      exchange: EXCHANGES.DIRECT,
      routingKey,
      payload: message,
      timeout,
      correlationId,
    });

    return response;
  }

  /**
   * Send email (convenience method)
   */
  async sendEmail(payload: {
    to: string | string[];
    subject: string;
    template: string;
    data: Record<string, unknown>;
  }): Promise<void> {
    await this.publishTopic(ROUTING_KEYS.EMAIL_SEND, payload);
  }

  /**
   * Send notification (convenience method)
   */
  async sendNotification(payload: {
    userId: string;
    type: 'push' | 'sms' | 'in-app';
    title: string;
    body: string;
    data?: Record<string, unknown>;
  }): Promise<void> {
    // Record over the union: adding a type without a routing key is a compile error
    const routingKeys: Record<typeof payload.type, string> = {
      push: ROUTING_KEYS.NOTIFICATION_PUSH,
      sms: ROUTING_KEYS.NOTIFICATION_SMS,
      'in-app': ROUTING_KEYS.NOTIFICATION_IN_APP,
    };
    await this.publishTopic(routingKeys[payload.type], payload);
  }

  /**
   * Dispatch webhook (convenience method)
   */
  async dispatchWebhook(payload: {
    url: string;
    event: string;
    data: Record<string, unknown>;
    headers?: Record<string, string>;
  }): Promise<void> {
    await this.publishTopic(ROUTING_KEYS.WEBHOOK_OUTGOING, payload, {
      persistent: true,
      priority: 5,
    });
  }

  private async publish<T>(
    exchange: string,
    routingKey: string,
    message: T,
    options?: PublishOptions
  ): Promise<void> {
    const correlationId = options?.correlationId ?? getCorrelationId() ?? 'unknown';

    const enrichedMessage = {
      ...message,
      _meta: {
        correlationId,
        publishedAt: new Date().toISOString(),
        exchange,
        routingKey,
      },
    };

    await this.amqpConnection.publish(exchange, routingKey, enrichedMessage, {
      correlationId,
      persistent: options?.persistent ?? true,
      priority: options?.priority,
      expiration: options?.expiration,
      headers: options?.headers,
    });

    this.logger.debug(
      `Message published: ${exchange}/${routingKey} - correlationId: ${correlationId}`
    );
  }
}
```

### Consumer Handler

```typescript
/**
 * Email Consumer Handler
 *
 * Example of a RabbitMQ message consumer with:
 * - Automatic ACK/NACK handling
 * - Dead letter queue on failure
 * - Correlation ID propagation
 */

import { Injectable, Logger } from '@nestjs/common';
import { RabbitSubscribe, Nack } from '@golevelup/nestjs-rabbitmq';
import { EXCHANGES, QUEUES, ROUTING_KEYS } from '../rabbitmq.module.js';
import { runWithContext, RequestContext } from '../../../../common/context/request-context.service.js';
import { EmailService } from '../../../email/email.service.js';

interface EmailMessage {
  to: string | string[];
  subject: string;
  template: string;
  data: Record<string, unknown>;
  _meta?: {
    correlationId: string;
    publishedAt: string;
  };
}

@Injectable()
export class EmailHandler {
  private readonly logger = new Logger(EmailHandler.name);

  constructor(private readonly emailService: EmailService) {}

  @RabbitSubscribe({
    exchange: EXCHANGES.TOPIC,
    routingKey: ROUTING_KEYS.EMAIL_SEND,
    queue: QUEUES.EMAIL,
    // Declared (with its dead-letter arguments) by RabbitMQModule; redeclaring without them fails with 406
    createQueueIfNotExists: false,
  })
  async handleEmailSend(message: EmailMessage): Promise<void | Nack> {
    const correlationId = message._meta?.correlationId ?? 'unknown';

    const context: RequestContext = {
      correlationId,
      startTime: Date.now(),
      metadata: {
        handler: 'EmailHandler.handleEmailSend',
        queue: QUEUES.EMAIL,
      },
    };

    return runWithContext(context, async () => {
      this.logger.log(`Processing email: correlationId ${correlationId}`); // never recipients (PII)

      try {
        await this.emailService.send(message);

        const duration = Date.now() - context.startTime;
        this.logger.log(`Email sent successfully in ${duration}ms`);

        // Return void to ACK the message
        return;
      } catch (error) {
        this.logger.error(
          `Failed to send email: ${message.subject}`,
          error instanceof Error ? error.stack : error
        );

        // false = don't requeue: dead-lettered on the first failure (no automatic retry; replay from the DLQ)
        return new Nack(false);
      }
    });
  }
}
```

One consumer per queue and message kind: two handlers on one queue compete for its messages whatever their routing keys,
and a handler that returns without doing the work acknowledges (deletes) the message. A bulk-mail path gets its own
queue and routing key.

`notifications.queue` needs its consumer, which handles every type:

```typescript
@RabbitSubscribe({ queue: QUEUES.NOTIFICATIONS, createQueueIfNotExists: false }) // bound in RabbitMQModule
async handleNotification(message: NotificationMessage): Promise<void | Nack> {
  try {
    switch (message.type) {
      case 'push': await this.push.send(message); return;
      case 'sms': await this.sms.send(message); return;
      case 'in-app': await this.inApp.save(message); return;
      default: throw new Error('unknown notification type'); // dead-letter, never ACK unprocessed
    }
  } catch (error: unknown) {
    this.logger.error('notification failed', error instanceof Error ? error.stack : undefined);
    return new Nack(false);
  }
}
```
