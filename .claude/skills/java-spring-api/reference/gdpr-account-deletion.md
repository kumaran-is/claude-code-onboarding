# GDPR Account Deletion Pattern — Spring Boot

> **Stack:** the code samples here are **Spring WebFlux** (use it only when justified: `java-spring-api/SKILL.md` → "Choose the stack: Spring MVC or WebFlux"). Spring MVC, the default, is covered by the tested code in `spring-boot-templates.md` → Spring MVC.

## Overview

Same flow as NestJS: request -> confirm -> grace period -> process deletion.
GDPR Article 17 requires all PII removed within 30 days of request.

## Flyway Migration

```sql
-- V__add_deletion_request.sql
CREATE TABLE deletion_request (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    -- Nullable + SET NULL: deleting the user must succeed and this row stays as evidence of the erasure
    user_id UUID UNIQUE REFERENCES app_user(id) ON DELETE SET NULL,
    requested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    scheduled_at TIMESTAMPTZ NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    processed_at TIMESTAMPTZ,
    CONSTRAINT chk_status CHECK (status IN ('PENDING','CANCELLED','PROCESSING','COMPLETED'))
);
```

## Service Pattern

```java
@Service
@RequiredArgsConstructor
public class AccountDeletionService {
    private static final Logger log = LoggerFactory.getLogger(AccountDeletionService.class);
    private final DeletionRequestRepository deletionRepo;
    private final UserRepository userRepo;
    private final AuditLogRepository auditRepo;
    private final TransactionalOperator txOp;
    private final EmailService emailService;

    public Mono<DeletionRequest> requestDeletion(UUID userId) {
        var scheduledAt = Instant.now().plus(Duration.ofDays(7));
        var request = new DeletionRequest(userId, scheduledAt);
        return deletionRepo.save(request)
            .flatMap(req -> emailService.sendDeletionConfirmation(userId, scheduledAt)
                .thenReturn(req))
            .doOnSuccess(req -> log.info("Deletion requested for user {}, scheduled {}", userId, scheduledAt));
    }

    public Mono<Void> cancelDeletion(UUID userId) {
        return deletionRepo.findByUserId(userId)
            .flatMap(req -> {
                req.setStatus(DeletionStatus.CANCELLED);
                return deletionRepo.save(req);
            })
            .doOnSuccess(v -> log.info("Deletion cancelled for user {}", userId))
            .then();
    }

    // Return the publisher (needs @EnableScheduling): Spring subscribes, and the delay starts after it completes
    @Scheduled(fixedDelay = 3600000) // every hour
    public Mono<Void> processPendingDeletions() {
        return deletionRepo.findDueIds(Instant.now())
            .concatMap(id -> deleteOne(id).onErrorResume(e -> {
                // The transaction rolled back, so it stays PENDING; alert on this log line (30-day deadline)
                log.error("Account deletion failed, will retry: request {}", id, e);
                return Mono.empty();
            }))
            .then();
    }

    private Mono<Void> deleteOne(UUID requestId) {
        return txOp.transactional(deletionRepo.lockIfPending(requestId) // empty if another instance has it
            .flatMap(req -> auditRepo.anonymizeByUserId(req.getUserId())
                .then(userRepo.deleteById(req.getUserId()))
                .then(deletionRepo.markCompleted(requestId))
                .doOnSuccess(v -> log.info("Account deletion completed: request {}", requestId))));
    }
}
```

## Repository

```java
public interface DeletionRequestRepository extends ReactiveCrudRepository<DeletionRequest, UUID> {

    Mono<DeletionRequest> findByUserId(UUID userId);

    @Query("SELECT id FROM deletion_request WHERE status = 'PENDING' AND scheduled_at <= :now ORDER BY scheduled_at")
    Flux<UUID> findDueIds(Instant now);

    @Query("SELECT * FROM deletion_request WHERE id = :id AND status = 'PENDING' FOR UPDATE SKIP LOCKED")
    Mono<DeletionRequest> lockIfPending(UUID id);

    @Modifying
    @Query("UPDATE deletion_request SET status = 'COMPLETED', processed_at = now() WHERE id = :id")
    Mono<Void> markCompleted(UUID id);
}
```

## Checklist

- [ ] Deletion request endpoint (POST /api/v1/account/delete)
- [ ] Confirmation email with cancel link
- [ ] 7-day grace period
- [ ] Cancel endpoint (POST /api/v1/account/delete/cancel)
- [ ] PII anonymized in audit logs
- [ ] Cascade delete user + related data
- [ ] Scheduled job processes expired requests
- [ ] External service cleanup (Stripe, Firebase Auth)
