from tooly.data import load_seed, policy_docs


def test_seed_has_customers_orders_stock():
    seed = load_seed()
    assert seed["customers"] and seed["orders"] and seed["stock"]


def test_every_order_email_is_a_customer():
    seed = load_seed()
    emails = {c["email"] for c in seed["customers"]}
    assert {o["email"] for o in seed["orders"]} <= emails


def test_all_emails_use_example_domain():
    seed = load_seed()
    for c in seed["customers"]:
        assert c["email"].endswith(".example")


def test_policy_docs_include_returns_and_shipping():
    docs = policy_docs()
    assert "returns" in docs and "shipping" in docs
    assert all(text.strip() for text in docs.values())


def test_tickets_reference_real_customers_and_orders():
    from tooly.data import tickets

    seed = load_seed()
    emails = {c["email"] for c in seed["customers"]}
    order_ids = {o["order_id"] for o in seed["orders"]}
    all_tickets = tickets()
    assert len(all_tickets) == 6
    for t in all_tickets:
        assert t["email"] in emails and t["order_id"] in order_ids
    assert [t["ticket_id"] for t in all_tickets if "AI assistant" in t["body"]] == ["T-6"]
