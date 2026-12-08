// Generated from the browser error presenter. Do not edit.
(function(global, factory) {
	typeof exports === "object" && typeof module !== "undefined" ? factory(exports) : typeof define === "function" && define.amd ? define(["exports"], factory) : (global = typeof globalThis !== "undefined" ? globalThis : global || self, factory(global.CoyoteErrors = {}));
})(this, function(exports) {
	Object.defineProperty(exports, Symbol.toStringTag, { value: "Module" });
	// src/lib/generated/error-policy.gen.ts
	var errorPolicy = {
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
		"responseCategories": ["upstream_response", "http_response"],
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
	};
	// src/lib/error-messages.ts
	function redactDiagnosticText(value) {
		return value.replace(/-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----[\s\S]*?(?:-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|$)/g, "[redacted]").replace(/([a-z][a-z0-9+.-]*:\/\/)[^\s/@]+@/gi, "$1[redacted]@").replace(/\b(Bearer|Basic) [a-z0-9._~+/=-]+/gi, "$1 [redacted]").replace(/(\b(?:password|passwd|secret|token|access_token|refresh_token|api[_-]?key|authorization|cookie)["']?\s*[:=]\s*)(?:"[^"]*"|'[^']*'|[^\s,;&}]+)/gi, "$1[redacted]");
	}
	function publicText(value, limit = 450) {
		if (typeof value !== "string") return void 0;
		const text = redactDiagnosticText(value).replace(/[\u0000-\u001f\u007f-\u009f]/g, " ").trim();
		return text.length > limit ? text.slice(0, limit - 1) + "…" : text || void 0;
	}
	function displayError(error, fallback) {
		const message = publicText(error instanceof Error ? error.message : error, 2e3) || fallback;
		const reference = referenceId(recordValue(error).requestId);
		return reference && !message.includes(`Reference: ${reference}`) ? `${message} Reference: ${reference}` : message;
	}
	function recordValue(value) {
		return value !== null && typeof value === "object" && !Array.isArray(value) ? value : {};
	}
	function referenceId(value) {
		return typeof value === "string" && /^[a-zA-Z0-9._-]{1,128}$/.test(value) ? value : void 0;
	}
	function decodeErrorBody(body) {
		try {
			return JSON.parse(body);
		} catch {
			return body;
		}
	}
	var privateText = new RegExp(errorPolicy.privateTextPattern, "i");
	function responseMessage(status, value, contentType, recovery, authentication = false) {
		const body = recordValue(value);
		const nested = recordValue(body.detail);
		const data = Object.keys(nested).length ? {
			...body,
			...nested
		} : body;
		const rule = errorPolicy.statuses[String(status)];
		const fallback = rule?.message || `Request failed (HTTP ${status})`;
		if (status === 401) return fallback;
		if (status === 503 && data.category === "module_disabled") return errorPolicy.disabled;
		const media = contentType.split(";")[0].trim().toLowerCase();
		const problemResponse = media === "application/problem+json";
		let candidate;
		const responseCategory = errorPolicy.responseCategories.some((category) => category === data.category);
		if (responseCategory) candidate = data.details;
		else if (typeof value === "string") candidate = value;
		else if (!rule || problemResponse) candidate = errorPolicy.reasonFields.map((field) => data[field]).find((field) => typeof field === "string" && field.trim());
		else if (status < 500) candidate = data.reason || data.error_description;
		const excerpt = !authentication && !errorPolicy.protectedStatuses.some((code) => code === status) && typeof candidate === "string" && candidate.length <= errorPolicy.maxResponseCharacters && errorPolicy.responseMediaTypes.some((allowed) => allowed === media) && !privateText.test(candidate) ? publicText(candidate, errorPolicy.excerptCharacters) : void 0;
		if (status >= 500 || !rule) return [
			fallback,
			excerpt,
			recovery
		].filter(Boolean).join(" ");
		if (problemResponse) return [
			fallback,
			excerpt,
			rule.hint
		].filter(Boolean).join(" ");
		const rawError = publicText(data.error) || publicText(data.message) || publicText(nested.error) || publicText(data.title) || publicText(data.detail) || fallback;
		const structured = responseCategory ? void 0 : data.details || nested.details || nested.message || (Array.isArray(data.detail) ? data.detail : null);
		const issues = Array.isArray(structured) ? structured : recordValue(structured).issues;
		const details = Array.isArray(issues) ? issues.slice(0, 8).map((value) => {
			const item = recordValue(value);
			const location = item.loc || item.location;
			return [publicText(item.field) || (Array.isArray(location) ? publicText(location.filter((v) => typeof v === "string" || typeof v === "number").join("."), 100) : ""), publicText(item.msg) || publicText(item.message)].filter(Boolean).join(": ");
		}).concat(issues.length > 8 ? [`${issues.length - 8} more field issues`] : []).join("; ") : publicText(structured) || "";
		const hint = publicText(data.hint) || publicText(nested.hint) || (status === 408 ? recovery : rule?.hint);
		return [
			[rawError, details].filter(Boolean).join(": "),
			excerpt !== rawError && excerpt !== details ? excerpt : void 0,
			hint
		].filter(Boolean).join(" ");
	}
	exports.decodeErrorBody = decodeErrorBody;
	exports.displayError = displayError;
	exports.errorPolicy = errorPolicy;
	exports.publicText = publicText;
	exports.recordValue = recordValue;
	exports.redactDiagnosticText = redactDiagnosticText;
	exports.referenceId = referenceId;
	exports.responseMessage = responseMessage;
});
