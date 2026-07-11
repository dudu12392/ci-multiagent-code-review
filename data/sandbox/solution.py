"""
Python HTTP Router - A lightweight, high-performance HTTP router with path parameters,
query parameters, and method-based routing.

Features:
- GET, POST, PUT, DELETE method routing
- Static path matching
- Path parameters (e.g., /users/:id)
- Query parameter parsing
- Concurrent safe with read-write lock
- 404 and 405 handling
- Wildcard path support
"""

import re
import urllib.parse
from typing import (
    Any,
    Callable,
    Dict,
    List,
    Optional,
    Tuple,
)
from threading import RLock


class HTTPRouter:
    """A high-performance HTTP router with path parameters and method-based routing.

    Supports GET, POST, PUT, DELETE methods with static paths, path parameters,
    and wildcard patterns. Thread-safe for concurrent access.
    """

    def __init__(self) -> None:
        """Initialize the router with an empty route tree."""
        self._lock = RLock()
        self._routes: Dict[str, Dict[str, Any]] = {
            "GET": {},
            "POST": {},
            "PUT": {},
            "DELETE": {},
        }
        self._not_found_handler: Optional[Callable[..., Any]] = None
        self._not_allowed_handler: Optional[Callable[..., Any]] = None

    def _validate_path(self, path: str) -> str:
        """Validate and normalize a path.

        Args:
            path: The URL path to validate.

        Returns:
            Normalized path string.

        Raises:
            ValueError: If path is invalid.
        """
        if not path:
            raise ValueError("Path cannot be empty")
        if not path.startswith("/"):
            raise ValueError(f"Path must start with '/': {path}")
        # Remove trailing slash except for root
        if len(path) > 1 and path.endswith("/"):
            path = path.rstrip("/")
        return path

    def _parse_path_segments(self, path: str) -> List[str]:
        """Parse a path into segments.

        Args:
            path: The URL path.

        Returns:
            List of path segments.
        """
        path = self._validate_path(path)
        segments = path.split("/")
        # First element is empty string before leading /
        return [s for s in segments if s]

    def _validate_param_names(self, segments: List[str]) -> None:
        """Validate that path parameter names are valid and not duplicated.

        Args:
            segments: List of path segments.

        Raises:
            ValueError: If parameter names are invalid or duplicated.
        """
        param_names: List[str] = []
        for segment in segments:
            if segment.startswith(":"):
                name = segment[1:]
                if not name:
                    raise ValueError("Path parameter name cannot be empty")
                if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", name):
                    raise ValueError(
                        f"Invalid path parameter name: '{name}'"
                    )
                if name in param_names:
                    raise ValueError(
                        f"Duplicate path parameter name: '{name}'"
                    )
                param_names.append(name)

    def _build_route_key(self, segments: List[str]) -> str:
        """Build a route key from path segments for the route tree.

        Args:
            segments: List of path segments.

        Returns:
            A string key representing the route pattern.
        """
        parts: List[str] = []
        for seg in segments:
            if seg.startswith(":"):
                parts.append(f":{seg[1:]}")
            elif seg.startswith("*"):
                parts.append(f"*{seg[1:]}")
            else:
                parts.append(seg)
        return "/" + "/".join(parts)

    def _match_route(
        self, method: str, path: str
    ) -> Tuple[Optional[Callable[..., Any]], Dict[str, str], bool]:
        """Match a route against the registered routes.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE).
            path: URL path to match.

        Returns:
            Tuple of (handler, params, is_wildcard_match).
        """
        segments = self._parse_path_segments(path)
        num_segments = len(segments)

        routes = self._routes.get(method, {})
        if not routes:
            return None, {}, False

        # Try exact match first (static paths)
        exact_key = "/" + "/".join(segments)
        if exact_key in routes:
            handler_info = routes[exact_key]
            return handler_info["handler"], {}, False

        # Try pattern matching
        best_match: Optional[Callable[..., Any]] = None
        best_params: Dict[str, str] = {}
        best_is_wildcard = False
        best_static_count = -1

        for route_key, handler_info in routes.items():
            route_segments = self._parse_path_segments(route_key)
            if len(route_segments) != num_segments:
                # Check if route has wildcard
                if route_segments and route_segments[-1].startswith("*"):
                    pass
                else:
                    continue

            params: Dict[str, str] = {}
            match = True
            static_count = 0
            is_wildcard = False

            for i, route_seg in enumerate(route_segments):
                if i >= num_segments:
                    if route_seg.startswith("*"):
                        # Wildcard captures remaining path
                        remaining = "/".join(segments[i:])
                        param_name = route_seg[1:]
                        if param_name:
                            params[param_name] = remaining
                        is_wildcard = True
                        break
                    match = False
                    break

                if route_seg.startswith(":"):
                    # Path parameter
                    param_name = route_seg[1:]
                    params[param_name] = segments[i]
                elif route_seg.startswith("*"):
                    # Wildcard
                    remaining = "/".join(segments[i:])
                    param_name = route_seg[1:]
                    if param_name:
                        params[param_name] = remaining
                    is_wildcard = True
                    break
                else:
                    # Static segment
                    if route_seg != segments[i]:
                        match = False
                        break
                    static_count += 1

            if match:
                # Prefer static paths over parameterized ones
                if (
                    best_match is None
                    or static_count > best_static_count
                    or (
                        static_count == best_static_count
                        and not is_wildcard
                        and best_is_wildcard
                    )
                ):
                    best_match = handler_info["handler"]
                    best_params = params
                    best_is_wildcard = is_wildcard
                    best_static_count = static_count

        return best_match, best_params, best_is_wildcard

    def _get_allowed_methods(self, path: str) -> List[str]:
        """Get all HTTP methods that have a handler for the given path.

        Args:
            path: The URL path.

        Returns:
            List of allowed HTTP methods.
        """
        allowed: List[str] = []
        segments = self._parse_path_segments(path)
        path_key = "/" + "/".join(segments)

        for method in ["GET", "POST", "PUT", "DELETE"]:
            routes = self._routes.get(method, {})
            if path_key in routes:
                allowed.append(method)
                continue
            # Check pattern matches
            for route_key in routes:
                route_segments = self._parse_path_segments(route_key)
                if len(route_segments) != len(segments):
                    continue
                match = True
                for i, route_seg in enumerate(route_segments):
                    if route_seg.startswith(":") or route_seg.startswith("*"):
                        continue
                    if route_seg != segments[i]:
                        match = False
                        break
                if match:
                    allowed.append(method)
                    break

        return allowed

    def register(
        self,
        method: str,
        path: str,
        handler: Callable[..., Any],
    ) -> None:
        """Register a handler for a given HTTP method and path.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE).
            path: URL path pattern (e.g., /users/:id).
            handler: Handler function.

        Raises:
            ValueError: If method is invalid or path is invalid.
        """
        method = method.upper()
        if method not in ("GET", "POST", "PUT", "DELETE"):
            raise ValueError(f"Unsupported HTTP method: {method}")

        path = self._validate_path(path)
        segments = self._parse_path_segments(path)
        self._validate_param_names(segments)

        route_key = self._build_route_key(segments)

        with self._lock:
            if method not in self._routes:
                self._routes[method] = {}
            self._routes[method][route_key] = {
                "handler": handler,
                "path": path,
                "segments": segments,
            }

    def get(
        self, path: str, handler: Callable[..., Any]
    ) -> None:
        """Register a GET handler.

        Args:
            path: URL path pattern.
            handler: Handler function.
        """
        self.register("GET", path, handler)

    def post(
        self, path: str, handler: Callable[..., Any]
    ) -> None:
        """Register a POST handler.

        Args:
            path: URL path pattern.
            handler: Handler function.
        """
        self.register("POST", path, handler)

    def put(
        self, path: str, handler: Callable[..., Any]
    ) -> None:
        """Register a PUT handler.

        Args:
            path: URL path pattern.
            handler: Handler function.
        """
        self.register("PUT", path, handler)

    def delete(
        self, path: str, handler: Callable[..., Any]
    ) -> None:
        """Register a DELETE handler.

        Args:
            path: URL path pattern.
            handler: Handler function.
        """
        self.register("DELETE", path, handler)

    def set_not_found_handler(
        self, handler: Callable[..., Any]
    ) -> None:
        """Set the default 404 handler.

        Args:
            handler: Handler function for 404 responses.
        """
        self._not_found_handler = handler

    def set_not_allowed_handler(
        self, handler: Callable[..., Any]
    ) -> None:
        """Set the default 405 handler.

        Args:
            handler: Handler function for 405 responses.
        """
        self._not_allowed_handler = handler

    def parse_query_params(self, query_string: str) -> Dict[str, List[str]]:
        """Parse query parameters from a query string.

        Supports repeated keys (e.g., ?a=1&a=2 returns {'a': ['1', '2']}).

        Args:
            query_string: The query string (without leading '?').

        Returns:
            Dictionary mapping parameter names to lists of values.
        """
        params: Dict[str, List[str]] = {}
        if not query_string:
            return params

        # Remove leading '?' if present
        if query_string.startswith("?"):
            query_string = query_string[1:]

        pairs = query_string.split("&")
        for pair in pairs:
            if not pair:
                continue
            if "=" in pair:
                key, value = pair.split("=", 1)
            else:
                key = pair
                value = ""

            # URL decode
            try:
                key = urllib.parse.unquote_plus(key)
                value = urllib.parse.unquote_plus(value)
            except Exception:
                key = key
                value = value

            if key not in params:
                params[key] = []
            params[key].append(value)

        return params

    def dispatch(
        self,
        method: str,
        path: str,
        query_string: str = "",
        **kwargs: Any,
    ) -> Any:
        """Dispatch a request to the appropriate handler.

        Args:
            method: HTTP method.
            path: URL path.
            query_string: Query string.
            **kwargs: Additional arguments passed to the handler.

        Returns:
            Result from the handler, or None if no handler found.
        """
        method = method.upper()

        # Parse query parameters
        query_params = self.parse_query_params(query_string)

        with self._lock:
            handler, path_params, _ = self._match_route(method, path)

        if handler is not None:
            return handler(
                path=path,
                method=method,
                params=path_params,
                query_params=query_params,
                **kwargs,
            )

        # Check if method is not allowed (but path exists for other methods)
        allowed_methods = self._get_allowed_methods(path)
        if allowed_methods:
            if self._not_allowed_handler:
                return self._not_allowed_handler(
                    path=path,
                    method=method,
                    allowed_methods=allowed_methods,
                    **kwargs,
                )
            return {
                "status": 405,
                "error": "Method Not Allowed",
                "allowed_methods": allowed_methods,
            }

        # 404 Not Found
        if self._not_found_handler:
            return self._not_found_handler(
                path=path, method=method, **kwargs
            )
        return {
            "status": 404,
            "error": "Not Found",
            "path": path,
        }

    def __repr__(self) -> str:
        """Return a string representation of the router."""
        route_count = sum(
            len(routes) for routes in self._routes.values()
        )
        return f"HTTPRouter(routes={route_count})"