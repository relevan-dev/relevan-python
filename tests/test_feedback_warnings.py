import warnings

import httpx
import respx

from relevan import AsyncClient, Client

BASE_URL = "https://api.dev.relevan.dev"
FEEDBACK_URL = f"{BASE_URL}/v1-beta/org-1/indexes/products/feedback"


@respx.mock
def test_send_feedback_emits_no_warning() -> None:
    respx.post(FEEDBACK_URL).mock(return_value=httpx.Response(202, json={"message": "ok"}))
    client = Client(api_key="relevan_test", base_url=BASE_URL)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        client.beta.send_feedback(
            "org-1", "products", action_name="click", query_id="query-1", object_id="sku-1"
        )


@respx.mock
async def test_async_send_feedback_emits_no_warning() -> None:
    respx.post(FEEDBACK_URL).mock(return_value=httpx.Response(202, json={"message": "ok"}))
    client = AsyncClient(api_key="relevan_test", base_url=BASE_URL)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        await client.beta.send_feedback(
            "org-1", "products", action_name="click", query_id="query-1", object_id="sku-1"
        )


def test_beta_warning_stays_importable_for_one_release() -> None:
    from relevan import RelevanBetaWarning

    assert issubclass(RelevanBetaWarning, UserWarning)
