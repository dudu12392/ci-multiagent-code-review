import pytest
import threading
import time
from typing import Dict, List, Any, Optional
from http_router import HTTPRouter


class TestHTTPRouterBasic:
    """Basic functionality tests for HTTPRouter."""

    def test_init(self):
        """Test router initialization."""
        router = HTTPRouter()
        assert router is not None
        assert repr(router) == "HTTPRouter(routes=0)"

    def test_register_and_match_get(self):
        """Test registering and matching a GET route."""
        router = HTTPRouter()
        handler_called = []

        def handler(**kwargs):
            handler_called.append(kwargs)
            return "OK"

        router.get("/users", handler)
        result = router.dispatch("GET", "/users")
        assert result == "OK"
        assert len(handler_called) == 1
        assert handler_called[0]["path"] == "/users"
        assert handler_called[0]["method"] == "GET"

    def test_register_and_match_post(self):
        """Test registering and matching a POST route."""
        router = HTTPRouter()
        handler_called = []

        def handler(**kwargs):
            handler_called.append(kwargs)
            return "Created"

        router.post("/users", handler)
        result = router.dispatch("POST", "/users")
        assert result == "Created"
        assert len(handler_called) == 1

    def test_register_and_match_put(self):
        """Test registering and matching a PUT route."""
        router = HTTPRouter()
        handler_called = []

        def handler(**kwargs):
            handler_called.append(kwargs)
            return "Updated"

        router.put("/users/1", handler)
        result = router.dispatch("PUT", "/users/1")
        assert result == "Updated"

    def test_register_and_match_delete(self):
        """Test registering and matching a DELETE route."""
        router = HTTPRouter()
        handler_called = []

        def handler(**kwargs):
            handler_called.append(kwargs)
            return "Deleted"

        router.delete("/users/1", handler)
        result = router.dispatch("DELETE", "/users/1")
        assert result == "Deleted"

    def test_multiple_routes_different_methods(self):
        """Test multiple routes with different HTTP methods."""
        router = HTTPRouter()
        results = []

        def get_handler(**kwargs):
            results.append("GET")
            return "GET OK"

        def post_handler(**kwargs):
            results.append("POST")
            return "POST OK"

        router.get("/users", get_handler)
        router.post("/users", post_handler)

        assert router.dispatch("GET", "/users") == "GET OK"
        assert router.dispatch("POST", "/users") == "POST OK"
        assert results == ["GET", "POST"]


class TestHTTPRouterPathParameters:
    """Tests for path parameter functionality."""

    def test_single_path_parameter(self):
        """Test extracting a single path parameter."""
        router = HTTPRouter()
        captured_params = []

        def handler(**kwargs):
            captured_params.append(kwargs.get("params", {}))
            return "OK"

        router.get("/users/:id", handler)
        router.dispatch("GET", "/users/123")
        assert captured_params[0] == {"id": "123"}

    def test_multiple_path_parameters(self):
        """Test extracting multiple path parameters."""
        router = HTTPRouter()
        captured_params = []

        def handler(**kwargs):
            captured_params.append(kwargs.get("params", {}))
            return "OK"

        router.get("/users/:user_id/posts/:post_id", handler)
        router.dispatch("GET", "/users/42/posts/99")
        assert captured_params[0] == {"user_id": "42", "post_id": "99"}

    def test_path_parameter_with_special_characters(self):
        """Test path parameters with special characters."""
        router = HTTPRouter()
        captured_params = []

        def handler(**kwargs):
            captured_params.append(kwargs.get("params", {}))
            return "OK"

        router.get("/items/:name", handler)
        router.dispatch("GET", "/items/some-item_name")
        assert captured_params[0] == {"name": "some-item_name"}

    def test_static_path_priority_over_parameter(self):
        """Test that static paths take priority over parameterized paths."""
        router = HTTPRouter()
        captured = []

        def static_handler(**kwargs):
            captured.append("static")
            return "Static"

        def param_handler(**kwargs):
            captured.append("param")
            return "Param"

        router.get("/users/list", static_handler)
        router.get("/users/:id", param_handler)

        assert router.dispatch("GET", "/users/list") == "Static"
        assert captured == ["static"]

    def test_path_parameter_not_matched_for_different_segment_count(self):
        """Test that path parameter doesn't match different segment count."""
        router = HTTPRouter()
        router.get("/users/:id", lambda **kwargs: "OK")
        result = router.dispatch("GET", "/users/123/profile")
        assert result is not None
        assert isinstance(result, dict)
        assert result.get("status") == 404


class TestHTTPRouterQueryParameters:
    """Tests for query parameter parsing."""

    def test_single_query_parameter(self):
        """Test parsing a single query parameter."""
        router = HTTPRouter()
        captured = []

        def handler(**kwargs):
            captured.append(kwargs.get("query_params", {}))
            return "OK"

        router.get("/users", handler)
        router.dispatch("GET", "/users", "name=John")
        assert captured[0] == {"name": ["John"]}

    def test_multiple_query_parameters(self):
        """Test parsing multiple query parameters."""
        router = HTTPRouter()
        captured = []

        def handler(**kwargs):
            captured.append(kwargs.get("query_params", {}))
            return "OK"

        router.get("/users", handler)
        router.dispatch("GET", "/users", "name=John&age=30")
        assert captured[0] == {"name": ["John"], "age": ["30"]}

    def test_repeated_query_parameters(self):
        """Test parsing repeated query parameters."""
        router = HTTPRouter()
        captured = []

        def handler(**kwargs):
            captured.append(kwargs.get("query_params", {}))
            return "OK"

        router.get("/search", handler)
        router.dispatch("GET", "/search", "tag=python&tag=testing&tag=router")
        assert captured[0] == {"tag": ["python", "testing", "router"]}

    def test_query_parameter_url_encoding(self):
        """Test URL-decoded query parameters."""
        router = HTTPRouter()
        captured = []

        def handler(**kwargs):
            captured.append(kwargs.get("query_params", {}))
            return "OK"

        router.get("/search", handler)
        router.dispatch("GET", "/search", "q=hello%20world&lang=python%2B")
        assert captured[0] == {"q": ["hello world"], "lang": ["python+"]}

    def test_empty_query_string(self):
        """Test empty query string."""
        router = HTTPRouter()
        captured = []

        def handler(**kwargs):
            captured.append(kwargs.get("query_params", {}))
            return "OK"

        router.get("/users", handler)
        router.dispatch("GET", "/users", "")
        assert captured[0] == {}

    def test_query_parameter_without_value(self):
        """Test query parameter without value."""
        router = HTTPRouter()
        captured = []

        def handler(**kwargs):
            captured.append(kwargs.get("query_params", {}))
            return "OK"

        router.get("/users", handler)
        router.dispatch("GET", "/users", "flag")
        assert captured[0] == {"flag": [""]}


class TestHTTPRouterErrorHandling:
    """Tests for error handling (404, 405)."""

    def test_404_not_found(self):
        """Test 404 for unmatched route."""
        router = HTTPRouter()
        result = router.dispatch("GET", "/nonexistent")
        assert isinstance(result, dict)
        assert result.get("status") == 404
        assert "Not Found" in result.get("error", "")

    def test_405_method_not_allowed(self):
        """Test 405 for method not allowed."""
        router = HTTPRouter()
        router.get("/users", lambda **kwargs: "OK")
        result = router.dispatch("POST", "/users")
        assert isinstance(result, dict)
        assert result.get("status") == 405
        assert "Method Not Allowed" in result.get("error", "")
        assert "GET" in result.get("allowed_methods", [])

    def test_405_with_multiple_allowed_methods(self):
        """Test 405 with multiple allowed methods."""
        router = HTTPRouter()
        router.get("/users", lambda **kwargs: "OK")
        router.post("/users", lambda **kwargs: "Created")
        result = router.dispatch("PUT", "/users")
        assert result.get("status") == 405
        assert "GET" in result.get("allowed_methods", [])
        assert "POST" in result.get("allowed_methods", [])

    def test_custom_404_handler(self):
        """Test custom 404 handler."""
        router = HTTPRouter()
        custom_called = []

        def custom_404(**kwargs):
            custom_called.append(kwargs)
            return {"status": 404, "message": "Custom Not Found"}

        router.set_not_found_handler(custom_404)
        result = router.dispatch("GET", "/nonexistent")
        assert result["message"] == "Custom Not Found"
        assert len(custom_called) == 1

    def test_custom_405_handler(self):
        """Test custom 405 handler."""
        router = HTTPRouter()
        custom_called = []

        def custom_405(**kwargs):
            custom_called.append(kwargs)
            return {"status": 405, "message": "Custom Not Allowed"}

        router.get("/users", lambda **kwargs: "OK")
        router.set_not_allowed_handler(custom_405)
        result = router.dispatch("POST", "/users")
        assert result["message"] == "Custom Not Allowed"
        assert len(custom_called) == 1


class TestHTTPRouterEdgeCases:
    """Tests for edge cases and boundary conditions."""

    def test_root_path(self):
        """Test root path routing."""
        router = HTTPRouter()
        handler_called = []

        def handler(**kwargs):
            handler_called.append(True)
            return "Root"

        router.get("/", handler)
        assert router.dispatch("GET", "/") == "Root"
        assert len(handler_called) == 1

    def test_trailing_slash_normalization(self):
        """Test trailing slash normalization."""
        router = HTTPRouter()
        handler_called = []

        def handler(**kwargs):
            handler_called.append(kwargs["path"])
            return "OK"

        router.get("/users", handler)
        router.dispatch("GET", "/users/")
        assert len(handler_called) == 1
        assert handler_called[0] == "/users"

    def test_path_with_multiple_slashes(self):
        """Test path with multiple consecutive slashes."""
        router = HTTPRouter()
        handler_called = []

        def handler(**kwargs):
            handler_called.append(kwargs["path"])
            return "OK"

        router.get("/users/list", handler)
        router.dispatch("GET", "//users//list")
        assert len(handler_called) == 1

    def test_empty_path_segment(self):
        """Test path with empty segment."""
        router = HTTPRouter()
        result = router.dispatch("GET", "/users//profile")
        assert result is not None
        assert isinstance(result, dict)
        assert result.get("status") == 404

    def test_case_sensitivity(self):
        """Test that routing is case-sensitive."""
        router = HTTPRouter()
        router.get("/Users", lambda **kwargs: "OK")
        result = router.dispatch("GET", "/users")
        assert isinstance(result, dict)
        assert result.get("status") == 404

    def test_duplicate_route_registration(self):
        """Test registering the same route twice."""
        router = HTTPRouter()
        calls = []

        def handler1(**kwargs):
            calls.append("handler1")
            return "First"

        def handler2(**kwargs):
            calls.append("handler2")
            return "Second"

        router.get("/users", handler1)
        router.get("/users", handler2)
        result = router.dispatch("GET", "/users")
        assert result == "Second"
        assert calls == ["handler2"]

    def test_invalid_path_registration(self):
        """Test registering invalid paths."""
        router = HTTPRouter()
        with pytest.raises(ValueError):
            router.get("", lambda **kwargs: "OK")
        with pytest.raises(ValueError):
            router.get("users", lambda **kwargs: "OK")


class TestHTTPRouterWildcard:
    """Tests for wildcard path support."""

    def test_wildcard_match(self):
        """Test wildcard path matching."""
        router = HTTPRouter()
        captured = []

        def handler(**kwargs):
            captured.append(kwargs.get("params", {}))
            return "Wildcard"

        router.get("/static/*filepath", handler)
        result = router.dispatch("GET", "/static/css/style.css")
        assert result == "Wildcard"
        assert captured[0] == {"filepath": "css/style.css"}

    def test_wildcard_root(self):
        """Test wildcard matching root of wildcard path."""
        router = HTTPRouter()
        captured = []

        def handler(**kwargs):
            captured.append(kwargs.get("params", {}))
            return "Wildcard"

        router.get("/static/*filepath", handler)
        result = router.dispatch("GET", "/static/")
        assert result == "Wildcard"
        assert captured[0] == {"filepath": ""}

    def test_wildcard_with_parameters(self):
        """Test wildcard combined with path parameters."""
        router = HTTPRouter()
        captured = []

        def handler(**kwargs):
            captured.append(kwargs.get("params", {}))
            return "OK"

        router.get("/users/:id/files/*filepath", handler)
        router.dispatch("GET", "/users/42/files/documents/report.pdf")
        assert captured[0] == {"id": "42", "filepath": "documents/report.pdf"}


class TestHTTPRouterConcurrency:
    """Tests for concurrent access safety."""

    def test_concurrent_registration(self):
        """Test concurrent route registration."""
        router = HTTPRouter()
        errors = []
        lock = threading.Lock()

        def register_route(method: str, path: str, idx: int):
            try:
                if method == "GET":
                    router.get(path, lambda **kwargs: f"Handler {idx}")
                elif method == "POST":
                    router.post(path, lambda **kwargs: f"Handler {idx}")
            except Exception as e:
                with lock:
                    errors.append(e)

        threads = []
        for i in range(100):
            method = "GET" if i % 2 == 0 else "POST"
            path = f"/test/{i}"
            t = threading.Thread(target=register_route, args=(method, path, i))
            threads.append(t)
            t.start()

        for t in threads:
            t.join()

        assert len(errors) == 0

    def test_concurrent_dispatch(self):
        """Test concurrent dispatch to the same route."""
        router = HTTPRouter()
        results = []
        lock = threading.Lock()

        def handler(**kwargs):
            return "OK"

        router.get("/shared", handler)

        def dispatch_request():
            result = router.dispatch("GET", "/shared")
            with lock:
                results.append(result)

        threads = []
        for _ in range(50):
            t = threading.Thread(target=dispatch_request)
            threads.append(t)
            t.start()

        for t in threads:
            t.join()

        assert len(results) == 50
        assert all(r == "OK" for r in results)

    def test_concurrent_registration_and_dispatch(self):
        """Test concurrent registration and dispatch."""
        router = HTTPRouter()
        errors = []
        lock = threading.Lock()

        def register_routes():
            for i in range(20):
                try:
                    router.get(f"/route/{i}", lambda **kwargs: f"Handler {i}")
                except Exception as e:
                    with lock:
                        errors.append(e)

        def dispatch_routes():
            for i in range(20):
                try:
                    router.dispatch("GET", f"/route/{i}")
                except Exception as e:
                    with lock:
                        errors.append(e)

        threads = []
        for _ in range(5):
            threads.append(threading.Thread(target=register_routes))
            threads.append(threading.Thread(target=dispatch_routes))

        for t in threads:
            t.start()

        for t in threads:
            t.join()

        assert len(errors) == 0

    def test_race_condition_detection(self):
        """Test for race conditions using multiple operations."""
        router = HTTPRouter()
        errors = []
        lock = threading.Lock()

        def mixed_operations():
            for i in range(50):
                try:
                    router.get(f"/dynamic/{i}", lambda **kwargs: "OK")
                    router.dispatch("GET", f"/dynamic/{i}")
                    router.dispatch("POST", f"/dynamic/{i}")
                except Exception as e:
                    with lock:
                        errors.append(e)

        threads = []
        for _ in range(10):
            t = threading.Thread(target=mixed_operations)
            threads.append(t)
            t.start()

        for t in threads:
            t.join()

        assert len(errors) == 0


class TestHTTPRouterPerformance:
    """Performance benchmarks for HTTPRouter."""

    def test_route_registration_speed(self):
        """Benchmark route registration speed."""
        router = HTTPRouter()
        start_time = time.time()
        num_routes = 1000

        for i in range(num_routes):
            router.get(f"/route/{i}", lambda **kwargs: "OK")

        elapsed = time.time() - start_time
        routes_per_second = num_routes / elapsed
        assert routes_per_second > 1000, f"Registration too slow: {routes_per_second:.0f} routes/s"

    def test_route_dispatch_speed(self):
        """Benchmark route dispatch speed."""
        router = HTTPRouter()
        num_routes = 100

        for i in range(num_routes):
            router.get(f"/route/{i}", lambda **kwargs: "OK")

        router.get("/target", lambda **kwargs: "OK")

        start_time = time.time()
        num_dispatches = 10000

        for _ in range(num_dispatches):
            router.dispatch("GET", "/target")

        elapsed = time.time() - start_time
        dispatches_per_second = num_dispatches / elapsed
        assert dispatches_per_second > 10000, f"Dispatch too slow: {dispatches_per_second:.0f} dispatches/s"

    def test_path_parameter_extraction_speed(self):
        """Benchmark path parameter extraction speed."""
        router = HTTPRouter()
        router.get("/users/:id/posts/:post_id", lambda **kwargs: "OK")

        start_time = time.time()
        num_dispatches = 5000

        for _ in range(num_dispatches):
            router.dispatch("GET", "/users/42/posts/99")

        elapsed = time.time() - start_time
        dispatches_per_second = num_dispatches / elapsed
        assert dispatches_per_second > 5000, f"Parameter extraction too slow: {dispatches_per_second:.0f} dispatches/s"

    def test_query_parameter_parsing_speed(self):
        """Benchmark query parameter parsing speed."""
        router = HTTPRouter()
        router.get("/search", lambda **kwargs: "OK")

        query_string = "q=test&page=1&limit=10&sort=name&order=asc"

        start_time = time.time()
        num_dispatches = 5000

        for _ in range(num_dispatches):
            router.dispatch("GET", "/search", query_string)

        elapsed = time.time() - start_time
        dispatches_per_second = num_dispatches / elapsed
        assert dispatches_per_second > 5000, f"Query parsing too slow: {dispatches_per_second:.0f} dispatches/s"


class TestHTTPRouterIntegration:
    """Integration tests combining multiple features."""

    def test_complete_api_workflow(self):
        """Test a complete API workflow with multiple routes."""
        router = HTTPRouter()
        storage: Dict[str, Dict[str, Any]] = {}
        results = []

        def create_user(**kwargs):
            params = kwargs.get("params", {})
            query = kwargs.get("query_params", {})
            user_id = str(len(storage) + 1)
            storage[user_id] = {"name": query.get("name", ["Unknown"])[0]}
            results.append(("create", user_id))
            return {"status": 201, "id": user_id}

        def get_user(**kwargs):
            params = kwargs.get("params", {})
            user_id = params.get("id")
            if user_id in storage:
                results.append(("get", user_id))
                return {"status": 200, "user": storage[user_id]}
            return {"status": 404}

        def list_users(**kwargs):
            results.append(("list",))
            return {"status": 200, "users": list(storage.values())}

        def update_user(**kwargs):
            params = kwargs.get("params", {})
            query = kwargs.get("query_params", {})
            user_id = params.get("id")
            if user_id in storage:
                storage[user_id]["name"] = query.get("name", ["Updated"])[0]
                results.append(("update", user_id))
                return {"status": 200}
            return {"status": 404}

        def delete_user(**kwargs):
            params = kwargs.get("params", {})
            user_id = params.get("id")
            if user_id in storage:
                del storage[user_id]
                results.append(("delete", user_id))
                return {"status": 204}
            return {"status": 404}

        router.post("/users", create_user)
        router.get("/users", list_users)
        router.get("/users/:id", get_user)
        router.put("/users/:id", update_user)
        router.delete("/users/:id", delete_user)

        # Create users
        router.dispatch("POST", "/users", "name=Alice")
        router.dispatch("POST", "/users", "name=Bob")
        assert len(storage) == 2

        # List users
        result = router.dispatch("GET", "/users")
        assert result["status"] == 200
        assert len(result["users"]) == 2

        # Get specific user
        result = router.dispatch("GET", "/users/1")
        assert result["status"] == 200
        assert result["user"]["name"] == "Alice"

        # Update user
        router.dispatch("PUT", "/users/1", "name=AliceUpdated")
        assert storage["1"]["name"] == "AliceUpdated"

        # Delete user
        router.dispatch("DELETE", "/users/2")
        assert "2" not in storage

        # Verify workflow order
        assert results == [
            ("create", "1"),
            ("create", "2"),
            ("list",),
            ("get", "1"),
            ("update", "1"),
            ("delete", "2"),
        ]

    def test_mixed_static_and_dynamic_routes(self):
        """Test mixed static and dynamic routes with correct priority."""
        router = HTTPRouter()
        captured = []

        def static_handler(**kwargs):
            captured.append(("static", kwargs.get("params", {})))
            return "Static"

        def dynamic_handler(**kwargs):
            captured.append(("dynamic", kwargs.get("params", {})))
            return "Dynamic"

        router.get("/users/list", static_handler)
        router.get("/users/:id", dynamic_handler)
        router.get("/users/:id/profile", dynamic_handler)

        # Static path should match first
        assert router.dispatch("GET", "/users/list") == "Static"
        assert captured[-1] == ("static", {})

        # Dynamic path should match
        assert router.dispatch("GET", "/users/42") == "Dynamic"
        assert captured[-1] == ("dynamic", {"id": "42"})

        # Dynamic path with more segments
        assert router.dispatch("GET", "/users/42/profile") == "Dynamic"
        assert captured[-1] == ("dynamic", {"id": "42"})

    def test_error_handling_with_custom_handlers(self):
        """Test error handling with custom 404 and 405 handlers."""
        router = HTTPRouter()
        errors = []

        def custom_404(**kwargs):
            errors.append(("404", kwargs.get("path"), kwargs.get("method")))
            return {"status": 404, "message": "Custom Not Found"}

        def custom_405(**kwargs):
            errors.append(("405", kwargs.get("path"), kwargs.get("method"), kwargs.get("allowed_methods")))
            return {"status": 405, "message": "Custom Not Allowed"}

        router.set_not_found_handler(custom_404)
        router.set_not_allowed_handler(custom_405)
        router.get("/existing", lambda **kwargs: "OK")

        # Test 404
        result = router.dispatch("GET", "/nonexistent")
        assert result["message"] == "Custom Not Found"
        assert errors[0] == ("404", "/nonexistent", "GET")

        # Test 405
        result = router.dispatch("POST", "/existing")
        assert result["message"] == "Custom Not Allowed"
        assert errors[1][0] == "405"
        assert errors[1][1] == "/existing"
        assert errors[1][2] == "POST"
        assert "GET" in errors[1][3]


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])