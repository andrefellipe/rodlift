# `rodlift.exceptions`

All warnings derive from `RodliftWarning` and all errors from `RodliftError` (itself a
`ValueError`), so either can be filtered or caught as a group:

```python
import warnings

from rodlift.exceptions import CorrelationRangeWarning

warnings.simplefilter("ignore", CorrelationRangeWarning)  # silence one kind
```

::: rodlift.exceptions
