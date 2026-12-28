const failures = {
  OAUTH_LOGIN_NOT_STARTED: { stage: "oauth", messageKey: "login_failure_oauth" },
  OAUTH_CODE_MISSING: { stage: "oauth", messageKey: "login_failure_oauth" },
  OAUTH_TOKEN_EXCHANGE_FAILED: { stage: "oauth", messageKey: "login_failure_oauth" },
  OAUTH_BASIC_FETCH_FAILED: { stage: "oauth", messageKey: "login_failure_oauth" },
  OAUTH_IDENTITY_INVALID: { stage: "oauth", messageKey: "login_failure_oauth" },
  OAUTH_SERVICE_UNAVAILABLE: { stage: "oauth", messageKey: "login_failure_oauth" },
  LOGIN_REDIRECT_UNAVAILABLE: { stage: "oauth", messageKey: "login_failure_oauth" },
  TRAINING_IDENTITY_UNAVAILABLE: { stage: "training", messageKey: "login_failure_training_unavailable" },
  TRAINING_SERVICE_UNAVAILABLE: { stage: "training", messageKey: "login_failure_training_unavailable" },
  TRAINING_INCOMPLETE: { stage: "training", messageKey: "login_failure_training_incomplete" },
  LOGIN_ELIGIBILITY_UNAVAILABLE: { stage: "eligibility", messageKey: "login_failure_eligibility_unavailable" },
  LOGIN_NOT_ELIGIBLE: { stage: "eligibility", messageKey: "login_denied_reason_not_eligible" },
  LOGIN_SESSION_UNAVAILABLE: { stage: "session", messageKey: "login_failure_session" },
  LOGIN_AUDIT_UNAVAILABLE: { stage: "audit", messageKey: "login_failure_audit" },
};
const dataHubKinds = new Set(["configuration", "timeout", "network", "authorization", "http", "service", "schema"]);
const databaseKinds = new Set(["db_operational_error", "db_programming_error", "db_error", "unexpected"]);
const listFields = new Set(["sso", "name", "phone", "email", "instName"]);
const schemaReasons = new Set([
  "invalid_json", "not_object", "missing_access_token", "empty_access_token",
  "not_array", "item_not_object", "empty_sso",
]);

function schemaReason(reason) {
  if (schemaReasons.has(reason)) return { reasonKey: `login_reason_${reason}` };
  const missingField = reason.startsWith("missing_") ? reason.slice("missing_".length) : null;
  if (missingField && listFields.has(missingField)) return { reasonKey: "login_reason_missing_field", field: missingField };
  const invalidField = reason.startsWith("invalid_type_") ? reason.slice("invalid_type_".length) : null;
  if (invalidField && listFields.has(invalidField)) return { reasonKey: "login_reason_invalid_field_type", field: invalidField };
  return null;
}

export function getLoginDiagnostic(errorCode, rawDetail) {
  const parts = (rawDetail || "").split(":");
  if (errorCode === "TRAINING_SERVICE_UNAVAILABLE" && (parts[0] === "token" || parts[0] === "list") && dataHubKinds.has(parts[1])) {
    if (parts[1] === "schema" && parts.length === 3) {
      const reason = schemaReason(parts[2]);
      if (!reason) return null;
      return { code: rawDetail, stepKey: `login_substep_${parts[0]}_parse`, ...reason };
    }
    if (parts.length === 2) {
      const action = parts[1] === "schema" ? "parse" : "request";
      return { code: rawDetail, stepKey: `login_substep_${parts[0]}_${action}`, reasonKey: `login_reason_${parts[1]}` };
    }
  }
  if (errorCode === "LOGIN_ELIGIBILITY_UNAVAILABLE" && parts.length === 2 && ["whitelist", "admin", "eligibility"].includes(parts[0]) && databaseKinds.has(parts[1])) {
    return { code: rawDetail, stepKey: `login_substep_${parts[0]}_lookup`, reasonKey: `login_reason_${parts[1]}` };
  }
  if (errorCode === "TRAINING_SERVICE_UNAVAILABLE" && rawDetail === "training:unexpected") {
    return { code: rawDetail, stepKey: "login_substep_training_internal", reasonKey: "login_reason_unexpected" };
  }
  if (errorCode === "LOGIN_AUDIT_UNAVAILABLE" && parts.length === 2 && parts[0] === "audit" && databaseKinds.has(parts[1])) {
    return { code: rawDetail, stepKey: "login_substep_audit_write", reasonKey: `login_reason_${parts[1]}` };
  }
  if (errorCode === "LOGIN_NOT_ELIGIBLE" && rawDetail === "eligibility:no_match") {
    return { code: rawDetail, stepKey: "login_substep_eligibility_match", reasonKey: "login_reason_no_match" };
  }
  if (errorCode === "TRAINING_IDENTITY_UNAVAILABLE" && rawDetail === "identity") {
    return { code: rawDetail, stepKey: "login_substep_identity_mapping", reasonKey: "login_reason_configuration" };
  }
  return null;
}

export function loginSubstepKey(errorCode) {
  if (errorCode === "OAUTH_TOKEN_EXCHANGE_FAILED") return "login_substep_oauth_token";
  if (errorCode === "OAUTH_BASIC_FETCH_FAILED" || errorCode === "OAUTH_IDENTITY_INVALID") return "login_substep_oauth_identity";
  if (errorCode === "LOGIN_REDIRECT_UNAVAILABLE") return "login_substep_oauth_redirect";
  if (errorCode === "LOGIN_SESSION_UNAVAILABLE") return "login_substep_session_setup";
  if (errorCode === "LOGIN_AUDIT_UNAVAILABLE") return "login_substep_audit_write";
  return null;
}

export function getLoginFailure(errorCode) {
  if (Object.prototype.hasOwnProperty.call(failures, errorCode)) {
    return { code: errorCode, ...failures[errorCode] };
  }
  return { code: "UNKNOWN_LOGIN_ERROR", stage: "unknown", messageKey: "login_denied_reason_generic" };
}

export function safeRequestId(value) {
  return /^[A-Za-z0-9_-]{1,100}$/.test(value || "") ? value : null;
}
