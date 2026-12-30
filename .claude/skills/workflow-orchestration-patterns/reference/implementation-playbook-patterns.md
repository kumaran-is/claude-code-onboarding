# Temporal Implementation Playbook — Entity, Fan-Out, Signals, Child Workflows

Split from `implementation-playbook.md` (SDK setup, saga) and `implementation-playbook-operations.md` (heartbeats, versioning, retries, client code, pitfalls) to stay within the 300-line reference limit. Same evidence: the Python code is executed on temporalio 1.36.1 / Python 3.14.10 (time-skipping test server); Java and NestJS snippets are illustrative.

---

## Entity Workflow (Actor Model) {#entity}

One workflow execution = one entity. Receives signals for mutations, handles queries for reads.

### Python — Shopping Cart Entity Workflow

```python
from dataclasses import dataclass, field
from datetime import timedelta
from temporalio import workflow

@dataclass
class CartItem:
    product_id: str
    quantity: int
    price_cents: int

@workflow.defn
class ShoppingCartWorkflow:
    def __init__(self) -> None:
        self._items: list[CartItem] = []
        self._checked_out: bool = False

    @workflow.run
    async def run(self, cart_id: str) -> str:
        # Cart expires 24 hours after start; wait_condition RAISES TimeoutError on timeout
        try:
            await workflow.wait_condition(lambda: self._checked_out, timeout=timedelta(hours=24))
        except TimeoutError:
            return f"Cart {cart_id} expired"
        return f"Cart {cart_id} checked out with {len(self._items)} items"

    @workflow.signal
    def add_item(self, item: CartItem) -> None:
        self._items.append(item)

    @workflow.signal
    def remove_item(self, product_id: str) -> None:
        self._items = [i for i in self._items if i.product_id != product_id]

    @workflow.signal
    def checkout(self) -> None:
        self._checked_out = True

    @workflow.query
    def get_items(self) -> list[CartItem]:
        return self._items

    @workflow.query
    def total_cents(self) -> int:
        return sum(i.price_cents * i.quantity for i in self._items)
```

### Java — Shopping Cart Entity Workflow

```java
@WorkflowInterface
public interface ShoppingCartWorkflow {
    @WorkflowMethod
    String run(String cartId);

    @SignalMethod
    void addItem(CartItem item);

    @SignalMethod
    void removeItem(String productId);

    @SignalMethod
    void checkout();

    @QueryMethod
    List<CartItem> getItems();

    @QueryMethod
    int getTotalCents();
}

@WorkflowImpl
public class ShoppingCartWorkflowImpl implements ShoppingCartWorkflow {
    private final List<CartItem> items = new ArrayList<>();
    private boolean checkedOut = false;

    @Override
    public String run(String cartId) {
        Workflow.await(Duration.ofHours(24), () -> checkedOut);
        return checkedOut
            ? "Cart " + cartId + " checked out"
            : "Cart " + cartId + " expired";
    }

    @Override public void addItem(CartItem item) { items.add(item); }
    @Override public void removeItem(String productId) { items.removeIf(i -> i.getProductId().equals(productId)); }
    @Override public void checkout() { checkedOut = true; }
    @Override public List<CartItem> getItems() { return Collections.unmodifiableList(items); }
    @Override public int getTotalCents() { return items.stream().mapToInt(i -> i.getPriceCents() * i.getQuantity()).sum(); }
}
```

---

## Fan-Out / Fan-In {#fanout}

Execute N tasks in parallel, aggregate results.

### Python — Parallel Document Processing

```python
import asyncio
from temporalio import workflow
from temporalio.workflow import ParentClosePolicy

@workflow.defn
class DocumentBatchWorkflow:
    @workflow.run
    async def run(self, document_ids: list[str]) -> dict[str, str]:
        # Fan-out: start all child workflows in parallel
        handles = [
            await workflow.start_child_workflow(
                ProcessDocumentWorkflow,
                args=[doc_id],
                id=f"process-doc-{doc_id}",
                parent_close_policy=ParentClosePolicy.TERMINATE,
            )
            for doc_id in document_ids
        ]

        # Fan-in: wait for all and collect results
        results = await asyncio.gather(*[h.result() for h in handles])
        return dict(zip(document_ids, results))
```

**Scaling rule:** Do not put 1M tasks in one workflow. Decompose: 1M tasks = 1K child workflows x 1K tasks each.

---

## Signals and Async Callbacks {#signals}

### Python — Human Approval Workflow

```python
@workflow.defn
class ApprovalWorkflow:
    def __init__(self) -> None:
        self._decision: bool | None = None

    @workflow.run
    async def run(self, request_id: str, timeout_hours: int = 48) -> str:
        try:
            await workflow.wait_condition(
                lambda: self._decision is not None, timeout=timedelta(hours=timeout_hours)
            )
        except TimeoutError:  # wait_condition RAISES on timeout; it does not return False
            return "timed_out"
        return "approved" if self._decision else "rejected"

    @workflow.signal
    def decide(self, approved: bool) -> None:
        if self._decision is None:  # first decision wins; duplicate signals are ignored
            self._decision = approved

    @workflow.query
    def pending(self) -> bool:
        return self._decision is None
```

Executed: approve, reject (a second, contradicting signal is ignored), and timeout (the time-skipping server fires the 48 h timer at once). Control: the old pattern `approved = await workflow.wait_condition(...)`; `if not approved` fails the timeout test: `wait_condition` returns `None` and raises `TimeoutError` on timeout, so the "timed out" branch was unreachable and the workflow failed instead.

---

## Child Workflows {#child}

Decompose large workflows for scalability and isolation.

### Python — Parent Dispatching Child Workflows

```python
import asyncio

from temporalio import workflow
from temporalio.workflow import ParentClosePolicy

@workflow.defn
class BulkNotificationWorkflow:
    @workflow.run
    async def run(self, user_ids: list[str], message: str) -> dict[str, str]:
        # Decompose into batches of 1000 to stay under history limits
        batch_size = 1000
        batches = [user_ids[i:i + batch_size] for i in range(0, len(user_ids), batch_size)]

        handles = [
            await workflow.start_child_workflow(
                NotificationBatchWorkflow,
                args=[batch, message],
                id=f"notify-batch-{idx}",
                parent_close_policy=ParentClosePolicy.TERMINATE,
            )
            for idx, batch in enumerate(batches)
        ]

        results = await asyncio.gather(*[h.result() for h in handles])
        return {"total_batches": len(batches), "results": results}
```
