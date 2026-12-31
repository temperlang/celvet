class _connected:
    def host_value(json: object, /) -> "CelValue":
        """Celvet's hostValue for Python: a value as `json.loads` gives it
        (dict, list, tuple, str, int, float, bool, None), with a dict or
        a list left unread, or an error for anything else."""
        # Exact types first, the usual case, then subclasses: bool
        # before int, its base.
        t = type(json)
        if t is str:
            return CelString(json)  # type: ignore[arg-type]
        if t is dict:
            return CelMap((), (), _no_keys, _no_keys, None, json)
        if t is list:
            return CelList((), None, None, json)
        if t is bool:
            return cel_bool(json)  # type: ignore[arg-type]
        if t is float:
            return _connected.double(json)  # type: ignore[arg-type]
        if t is int:
            return _connected.whole(json)  # type: ignore[arg-type]
        if json is None:
            return cel_null
        if isinstance(json, str):
            return CelString(json)
        if isinstance(json, dict):
            return CelMap((), (), _no_keys, _no_keys, None, json)
        if isinstance(json, (list, tuple)):
            return CelList((), None, None, json)
        if isinstance(json, bool):
            return cel_bool(json)
        if isinstance(json, int):
            return _connected.whole(json)
        if isinstance(json, float):
            return _connected.double(json)
        return CelError("not a JSON value")

    def double(x: float, /) -> "CelValue":
        # Finite: x - x is 0.0, and NaN for NaN and the infinities.
        return CelDouble(x) if x - x == 0.0 else CelError(f"JSON number out of range: {x!r}")

    def whole(x: int, /) -> "CelValue":
        try:
            return _connected.double(float(x))
        except OverflowError:
            return CelError("JSON number out of range: an int past a double's range")

    def read_host_object(json: object, /) -> "CelMap":
        """A dict's entries, one level, building the map's index directly.
        A key that isn't a string raises a CelEvaluationError, as no
        CEL error value can stand for the map."""
        keys: list[CelValue] = []
        values: list[CelValue] = []
        index: dict[str, int] = {}
        if isinstance(json, dict):
            value = _connected.host_value
            for name, item in json.items():
                if not isinstance(name, str):
                    raise _connected.bad_key(name)
                index[name] = len(keys)
                keys.append(CelString(name))
                values.append(value(item))
        return CelMap(tuple(keys), tuple(values), _MappingProxyType(index), _no_keys)

    def bad_key(name: object, /) -> "CelEvaluationError":
        return CelEvaluationError(f"JSON object keys must be strings, not {type(name).__name__}")

    def host_length(json: object, /) -> int:
        """A dict's or a list's length, without reading its items, or -1.
        A dict's keys must all be strings, as when it's read, which
        `map(type, …)` checks at C's speed."""
        if isinstance(json, dict):
            if set(map(type, json)) - {str}:
                for name in json:
                    if not isinstance(name, str):
                        raise _connected.bad_key(name)
            return len(json)
        if isinstance(json, (list, tuple)):
            return len(json)
        return -1

    def read_host_array(json: object, /) -> "tuple[CelValue, ...]":
        """A list's items, one level."""
        if not isinstance(json, (list, tuple)):
            return ()
        value = _connected.host_value
        return tuple([value(item) for item in json])

    def json_values_of(text: str, /) -> "tuple[object, ...]":
        """JSON text as Python's own values, for tests."""
        import json

        return (json.loads(text),)

    def odd_json_values() -> "tuple[object, ...]":
        """Dicts whose keys aren't all strings, for tests."""
        return ({1: "a"}, {"a": 1, None: 2})
