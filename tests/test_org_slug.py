import httpx
import respx

from relevan import AsyncClient, Client

BASE_URL = "https://api.dev.relevan.dev"

SEARCH_BODY = {
    "results": [],
    "searchContext": {
        "queryUsed": "tetra",
        "totalHits": 0,
        "matchedTerms": [],
        "topContributingFields": [],
        "titleField": "name",
        "scoringSummary": "",
        "suggestions": "",
        "searchableFields": ["name"],
        "sessionId": "session-1",
        "queryId": "query-1",
    },
    "took": 1,
}


@respx.mock
def test_slug_from_organizations_list_goes_into_the_path_unchanged() -> None:
    respx.get(f"{BASE_URL}/v1/organizations").mock(
        return_value=httpx.Response(
            200, json=[{"id": "org_01J8ZK", "name": "Acme", "slug": "acme"}]
        )
    )
    search = respx.post(f"{BASE_URL}/v1/acme/indexes/products/search").mock(
        return_value=httpx.Response(200, json=SEARCH_BODY)
    )
    usage = respx.get(f"{BASE_URL}/v1/acme/usage").mock(
        return_value=httpx.Response(
            200,
            json={
                "tier": "starter",
                "storage": {"usedBytes": 0, "limitBytes": None, "remainingBytes": None},
            },
        )
    )
    feedback = respx.post(f"{BASE_URL}/v1-beta/acme/indexes/products/feedback").mock(
        return_value=httpx.Response(202, json={"message": "Feedback accepted"})
    )
    client = Client(api_key="relevan_test", base_url=BASE_URL)

    org = client.organizations.list()[0]
    client.search.search(org.slug, "products", query="tetra")
    client.usage.get(org.slug)
    client.beta.send_feedback(
        org.slug, "products", action_name="click", query_id="query-1", object_id="sku-1"
    )

    assert search.calls.last.request.url.raw_path == b"/v1/acme/indexes/products/search"
    assert usage.calls.last.request.url.raw_path == b"/v1/acme/usage"
    assert feedback.calls.last.request.url.raw_path == b"/v1-beta/acme/indexes/products/feedback"


@respx.mock
async def test_async_client_puts_the_slug_in_the_path_unchanged() -> None:
    route = respx.post(f"{BASE_URL}/v1/acme-labs/indexes/products/search").mock(
        return_value=httpx.Response(200, json=SEARCH_BODY)
    )
    async with AsyncClient(api_key="relevan_test", base_url=BASE_URL) as client:
        await client.search.search("acme-labs", "products", query="tetra")

    assert route.calls.last.request.url.raw_path == b"/v1/acme-labs/indexes/products/search"
