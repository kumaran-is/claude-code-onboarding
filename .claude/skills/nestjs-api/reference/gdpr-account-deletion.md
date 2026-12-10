# GDPR Account Deletion Pattern — NestJS

## Overview

GDPR Article 17 (Right to Erasure) requires a complete account deletion flow. Users must be able to request deletion, confirm it, and have all PII removed within 30 days.

## Flow

1. User requests deletion -> creates a `DeletionRequest` record with 7-day grace period
2. Confirmation email sent with cancel link
3. After grace period expires, background job processes deletion
4. All PII anonymized or hard-deleted; non-PII audit records retained with anonymized references

## Prisma Schema

```prisma
model DeletionRequest {
  id          String          @id @default(uuid())
  userId      String?         @unique // null once the user is erased; the request row stays as evidence
  requestedAt DateTime        @default(now())
  scheduledAt DateTime        // requestedAt + 7 days
  status      DeletionStatus  @default(PENDING)
  processedAt DateTime?
  user        User?           @relation(fields: [userId], references: [id], onDelete: SetNull)
}
// User also needs the back-relation field: deletionRequest DeletionRequest?

enum DeletionStatus {
  PENDING
  CANCELLED
  PROCESSING
  COMPLETED
}
```

## Service Pattern

```typescript
@Injectable()
export class AccountDeletionService {
  private readonly logger = new Logger(AccountDeletionService.name);

  constructor(
    private readonly prisma: PrismaService,
    private readonly emailService: EmailService,
  ) {}

  async requestDeletion(userId: string): Promise<DeletionRequest> {
    const user = await this.prisma.client.user.findUniqueOrThrow({ where: { id: userId } });
    const scheduledAt = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000);

    const request = await this.prisma.client.deletionRequest.create({
      data: { userId, scheduledAt },
    });

    await this.emailService.sendTransactional(
      user.email,
      'Account Deletion Scheduled',
      `Your account will be deleted on ${scheduledAt.toISOString()}. Cancel: <link>`,
    );

    this.logger.log(`Deletion requested for user ${userId}, scheduled ${scheduledAt}`);
    return request;
  }

  async cancelDeletion(userId: string): Promise<void> {
    await this.prisma.client.deletionRequest.update({
      where: { userId },
      data: { status: 'CANCELLED' },
    });
    this.logger.log(`Deletion cancelled for user ${userId}`);
  }

  async processPendingDeletions(): Promise<void> {
    // A PENDING row with no user means the account is already gone (onDelete: SetNull): close it.
    await this.prisma.client.deletionRequest.updateMany({
      where: { status: 'PENDING', userId: null },
      data: { status: 'COMPLETED', processedAt: new Date() },
    });
    const due = await this.prisma.client.deletionRequest.findMany({
      where: { status: 'PENDING', scheduledAt: { lte: new Date() }, userId: { not: null } },
    });
    const failed: string[] = [];

    for (const request of due) {
      const { userId } = request;
      if (userId === null) continue; // excluded by the query; narrows the type
      try {
        await this.prisma.client.$transaction(async (tx) => {
          const noPayloads = { oldValues: Prisma.DbNull, newValues: Prisma.DbNull, metadata: Prisma.DbNull };
          // 1. Anonymize audit rows ABOUT the user (another actor's identity stays) ...
          await tx.auditLog.updateMany({ where: { entityType: 'User', entityId: userId }, data: noPayloads });
          // ... and rows written BY the user: actor, session, network identifiers and payloads
          await tx.auditLog.updateMany({
            where: { userId },
            data: { ...noPayloads, userId: null, sessionId: null, ipAddress: null, userAgent: null },
          });
          // 2. Delete user data (every other relation to User needs its own onDelete)
          await tx.user.delete({ where: { id: userId } });
          // 3. Mark deletion complete
          await tx.deletionRequest.update({
            where: { id: request.id },
            data: { status: 'COMPLETED', processedAt: new Date() },
          });
        });
        this.logger.log(`Deletion completed for request ${request.id}`);
      } catch (error) {
        // One failing account must not block the others past their legal deadline.
        this.logger.error(`Deletion failed for request ${request.id}`, error instanceof Error ? error.stack : String(error));
        failed.push(request.id);
      }
    }
    if (failed.length > 0) throw new Error(`${failed.length} deletion request(s) failed: ${failed.join(', ')}`);
  }
}
```

## Cron Job

```typescript
@Cron(CronExpression.EVERY_HOUR)
async handlePendingDeletions() {
  await this.accountDeletionService.processPendingDeletions();
}
```

## Checklist

- [ ] Deletion request endpoint exists (POST /api/v1/account/delete)
- [ ] Confirmation email sent with cancel link
- [ ] 7-day grace period before processing
- [ ] Cancel endpoint exists (POST /api/v1/account/delete/cancel)
- [ ] PII anonymized in audit logs (not hard-deleted)
- [ ] User record and related data cascade-deleted
- [ ] Background job processes expired requests
- [ ] Integration test against a real database runs the job and asserts the user is gone, no audit row holds their data and the request is COMPLETED
- [ ] Firebase Auth user deleted (if using Firebase)
- [ ] External service data deleted (Stripe customer, etc.)
