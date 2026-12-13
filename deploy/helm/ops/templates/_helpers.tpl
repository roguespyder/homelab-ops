{{- define "ops.name" -}}
{{- if gt (len .Release.Name) 45 -}}{{- printf "ops-%s-%s" (trunc 36 .Release.Name) (sha256sum .Release.Name | trunc 8) -}}{{- else -}}{{- printf "ops-%s" .Release.Name -}}{{- end -}}
{{- end -}}
{{- define "ops.image" -}}
{{- $repo := required "image repository required" .repository -}}
{{- if .digest -}}
{{- if not (regexMatch "^sha256:[0-9a-f]{64}$" .digest) -}}{{ fail "invalid image digest" }}{{- end -}}
{{- printf "%s@%s" $repo .digest -}}
{{- else -}}
{{- printf "%s:%s" $repo (required "image tag or digest required" .tag) -}}
{{- end -}}
{{- end -}}
