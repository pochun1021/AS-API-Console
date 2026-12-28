import { Alert, Box, Button, Stack, Typography } from "@mui/material";
import { useSearchParams } from "react-router-dom";
import { useLocale } from "../i18n/locale";
import { redirectToLogin } from "../utils/navigation";
import { getLoginDiagnostic, getLoginFailure, loginSubstepKey, safeRequestId } from "../utils/loginFailure";

export default function LoginDeniedPage() {
  const { t } = useLocale();
  const [searchParams] = useSearchParams();
  const failure = getLoginFailure(searchParams.get("error"));
  const diagnostic = getLoginDiagnostic(failure.code, searchParams.get("detail"));
  const substepKey = diagnostic?.stepKey || loginSubstepKey(failure.code);
  const requestId = safeRequestId(searchParams.get("request_id"));
  const isPreview = searchParams.get("preview") === "1";
  const isEligibilityDenial = failure.code === "LOGIN_NOT_ELIGIBLE";

  return (
    <Box
      sx={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        px: 2,
        background: "linear-gradient(180deg, #f4f7fb 0%, #e9eef7 100%)"
      }}
    >
      <Stack spacing={2.5} sx={{ width: "100%", maxWidth: 640 }}>
        {isPreview ? <Alert severity="info">{t("login_denied_preview_notice")}</Alert> : null}
        <Typography variant="h4" component="h1">
          {t(isEligibilityDenial ? "login_denied_title" : "login_error_title")}
        </Typography>
        <Alert severity={isEligibilityDenial || failure.code === "TRAINING_INCOMPLETE" ? "warning" : "error"}>
          <Stack spacing={0.75}>
            <Typography variant="body1">{t(failure.messageKey)}</Typography>
            <Typography variant="body2">{`${t("login_failure_stage_label")}: ${t(`login_stage_${failure.stage}`)}`}</Typography>
            {substepKey ? <Typography variant="body2">{`${t("login_failure_substep_label")}: ${t(substepKey)}`}</Typography> : null}
            {diagnostic ? <Typography variant="body2">{`${t("login_failure_reason_label")}: ${t(diagnostic.reasonKey).replace("{field}", diagnostic.field || "")}`}</Typography> : null}
            {diagnostic ? <Typography variant="body2">{`${t("login_failure_detail_label")}: ${diagnostic.code}`}</Typography> : null}
            <Typography variant="body2">{`${t("login_failure_code_label")}: ${failure.code}`}</Typography>
            <Typography variant="body2">{`${t("login_error_request_id_label")}: ${requestId || t("login_error_request_id_missing")}`}</Typography>
          </Stack>
        </Alert>
        <Button
          variant="contained"
          onClick={redirectToLogin}
          sx={{ alignSelf: "flex-start" }}
        >
          {t("login_denied_retry")}
        </Button>
      </Stack>
    </Box>
  );
}
