class _connected:
    def cel_from_host_json(json: object, /) -> "CelValue":
        """Celvet's celFromHostJson for Python: values as `json.loads` gives
        them (dict, list, tuple, str, int, float, bool, None), or a
        `std/json` tree. Builds each map's index directly, with no copies."""
        from math import isfinite

        def double(x: float) -> "CelValue":
            if not isfinite(x):
                raise CelEvaluationError(f"JSON number out of range: {x!r}")
            return CelDouble(x)

        def whole(x: int) -> "CelValue":
            try:
                return double(float(x))
            except OverflowError:
                raise CelEvaluationError("JSON number out of range: an int past a double's range") from None

        def members(x: "dict[object, object]") -> "CelValue":
            keys: list[CelValue] = []
            values: list[CelValue] = []
            index: dict[str, int] = {}
            for name, value in x.items():
                if not isinstance(name, str):
                    raise CelEvaluationError(f"JSON object keys must be strings, not {type(name).__name__}")
                index[name] = len(keys)
                keys.append(CelString(name))
                values.append(convert(value))
            return CelMap(tuple(keys), tuple(values), _MappingProxyType(index), _no_keys)

        def elements(x: "list[object] | tuple[object, ...]") -> "CelValue":
            return CelList(tuple([convert(item) for item in x]))

        def convert(x: object) -> "CelValue":
            # Exact types first, the usual case, then subclasses: bool
            # before int, its base.
            t = type(x)
            if t is str:
                return CelString(x)  # type: ignore[arg-type]
            if t is dict:
                return members(x)  # type: ignore[arg-type]
            if t is list:
                return elements(x)  # type: ignore[arg-type]
            if t is bool:
                return cel_bool(x)  # type: ignore[arg-type]
            if t is int:
                return whole(x)  # type: ignore[arg-type]
            if t is float:
                return double(x)  # type: ignore[arg-type]
            if x is None:
                return cel_null
            if isinstance(x, str):
                return CelString(x)
            if isinstance(x, dict):
                return members(x)  # type: ignore[arg-type]
            if isinstance(x, (list, tuple)):
                return elements(x)  # type: ignore[arg-type]
            if isinstance(x, bool):
                return cel_bool(x)
            if isinstance(x, int):
                return whole(x)
            if isinstance(x, float):
                return double(x)
            if isinstance(x, _JsonSyntaxTree):
                return cel_from_json(x)
            raise CelEvaluationError("not a JSON value")

        return convert(json)

    def host_json_of(text: str, /) -> object:
        """JSON text as Python's own values, for tests."""
        import json

        return json.loads(text)
