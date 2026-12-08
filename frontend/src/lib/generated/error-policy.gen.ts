// Generated from the Core error policy in OpenAPI. Do not edit.
export const errorPolicy = {
  "disabled": "This feature is temporarily unavailable. Follow Retry-After or contact an administrator.",
  "excerptCharacters": 450,
  "maxResponseCharacters": 4096,
  "privateTextPattern": "[<>\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\x7f]|^\\s*[\\[{]|(?:^|\\n)\\s*(?:traceback\\b|at\\s+\\S+\\s*\\(|file\\s+[\"']|caused by:)|(?:^|\\s)(?:/[\\w.-]+/|[A-Za-z]:\\\\)|\\b(?:patient|specimen|sample|case)[ _-]*(?:id|name|number)\\s*[:=]|\\b(?:set-cookie|cookie|authorization|x-[\\w-]*(?:key|token))\\s*:|-----BEGIN |\\b(?:mongodb(?:\\+srv)?|redis|https?)://",
  "protectedStatuses": [
    401,
    403,
    407
  ],
  "readHint": "Check your connection and try loading the data again. Contact support if it persists.",
  "reasonFields": [
    "detail",
    "title",
    "message",
    "error",
    "reason",
    "error_description"
  ],
  "responseCategories": [
    "upstream_response",
    "http_response"
  ],
  "responseMediaTypes": [
    "",
    "text/plain",
    "application/json",
    "application/problem+json"
  ],
  "statuses": {
    "400": {
      "code": "invalid_request",
      "hint": "Check the request values and try again.",
      "message": "The request could not be accepted."
    },
    "401": {
      "code": "authentication_required",
      "hint": "Sign in again to continue.",
      "message": "Check your credentials and sign in again."
    },
    "403": {
      "code": "access_denied",
      "hint": "Contact an administrator if this access is expected.",
      "message": "Access was denied."
    },
    "404": {
      "code": "not_found",
      "hint": "Refresh the page and check that the resource is still available.",
      "message": "The requested resource was not found."
    },
    "405": {
      "code": "method_not_allowed",
      "hint": "Use one of the methods listed in the Allow response header.",
      "message": "This action is not supported at this address."
    },
    "406": {
      "code": "not_acceptable",
      "hint": "Request a response format supported by this endpoint.",
      "message": "The requested response format is not supported."
    },
    "408": {
      "code": "request_timeout",
      "hint": "Check whether the operation completed before submitting it again.",
      "message": "The request timed out."
    },
    "409": {
      "code": "conflict",
      "hint": "Reload the current record and review your changes before retrying.",
      "message": "The change conflicts with the current record."
    },
    "410": {
      "code": "gone",
      "hint": "This resource is no longer available. Refresh the resource list.",
      "message": "This resource is no longer available."
    },
    "412": {
      "code": "precondition_failed",
      "hint": "Reload the current version before retrying the change.",
      "message": "The record has changed."
    },
    "413": {
      "code": "payload_too_large",
      "hint": "Reduce the upload size or ask an administrator about the upload limit.",
      "message": "The upload is too large."
    },
    "415": {
      "code": "unsupported_media_type",
      "hint": "Use the content type and file format documented for this endpoint.",
      "message": "This file or request format is not supported."
    },
    "422": {
      "code": "validation_failed",
      "hint": "Correct the listed fields or conditions before retrying.",
      "message": "Validation failed."
    },
    "428": {
      "code": "precondition_required",
      "hint": "Supply the version or precondition required by this endpoint.",
      "message": "This action requires a record version or precondition."
    },
    "429": {
      "code": "rate_limited",
      "hint": "Wait before retrying. Follow Retry-After when provided.",
      "message": "Too many requests."
    },
    "500": {
      "code": "internal_error",
      "hint": "Check the operation status before retrying. Contact support with the reference ID.",
      "message": "The server could not complete the request."
    },
    "502": {
      "code": "upstream_error",
      "hint": "A dependent service failed. Check the operation status before retrying.",
      "message": "A dependent service failed."
    },
    "503": {
      "code": "service_unavailable",
      "hint": "The service is temporarily unavailable. Check the operation status before retrying.",
      "message": "Coyote4 is temporarily unavailable."
    },
    "504": {
      "code": "upstream_timeout",
      "hint": "A dependent service timed out. Check whether the operation completed before retrying.",
      "message": "A dependent service timed out."
    }
  },
  "unknownHint": "Contact support with the reference ID.",
  "writeHint": "Check the operation status before resubmitting."
} as const
