import { useEffect, useState, type FormEvent } from "react";

import { getTitleSettings, listTitleModels, saveTitleSettings } from "@/api/titleSettings";
import { Button } from "@/components/ui/Button";
import { Field, Select, TextArea, TextInput } from "@/components/ui/Field";
import { showInfo } from "@/stores/toast";
import type { TitleSettings as Settings, TitleSettingsDraft } from "@/types/titleSettings";
import { TITLE_MAX_LENGTH } from "@/utils/constants";
import { messageOf } from "@/utils/errors";
import { MAX_BATCH, MAX_PROMPT, titleDraft, titleSettingsActions } from "@/utils/titleSettings";

export function TitleSettings() {
  const [initial, setInitial] = useState<Settings | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    getTitleSettings().then(
      (value) => {
        if (active) setInitial(value);
      },
      (reason: unknown) => {
        if (active) setError(messageOf(reason));
      },
    );
    return () => {
      active = false;
    };
  }, [attempt]);

  if (initial) return <TitleForm initial={initial} />;
  if (!error) return <p role="status">正在读取标题设置…</p>;
  return (
    <div className="flex items-center gap-3 text-danger" role="alert">
      {error}
      <Button
        onClick={() => {
          setError("");
          setAttempt((value) => value + 1);
        }}
      >
        重新读取
      </Button>
    </div>
  );
}

interface SectionProps {
  draft: TitleSettingsDraft;
  update: (changes: Partial<TitleSettingsDraft>) => void;
}

interface ServiceProps extends SectionProps {
  hasKey: boolean;
  changedAddress: boolean;
  local: boolean;
  models: string[] | null;
  canRead: boolean;
  reading: boolean;
  readModels: () => void;
}

function TitleForm({ initial }: { initial: Settings }) {
  const [saved, setSaved] = useState(initial);
  const [draft, setDraft] = useState(() => titleDraft(initial));
  const [models, setModels] = useState<string[] | null>(null);
  const [busy, setBusy] = useState<"models" | "save" | null>(null);
  const [error, setError] = useState("");
  const actions = titleSettingsActions(saved, draft);

  const update = (changes: Partial<TitleSettingsDraft>): void => {
    if (busy) return;
    if (
      changes.baseUrl !== undefined ||
      changes.apiKey !== undefined ||
      changes.clearKey !== undefined
    ) {
      setModels(null);
    }
    setDraft((current) => ({ ...current, ...changes }));
    setError("");
  };

  const save = async (event: FormEvent): Promise<void> => {
    event.preventDefault();
    if (!actions.canSave || busy) return;
    setBusy("save");
    setError("");
    try {
      const next = await saveTitleSettings(actions.input);
      setSaved(next);
      setDraft(titleDraft(next));
      showInfo(draft.clearKey ? "标题设置已保存，密钥已清除。" : "AI 英文标题设置已保存。");
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(null);
    }
  };

  const readModels = async (): Promise<void> => {
    if (!actions.canRead || busy) return;
    setBusy("models");
    setError("");
    setModels(null);
    try {
      setModels(await listTitleModels());
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setBusy(null);
    }
  };

  return (
    <form noValidate onSubmit={(event) => void save(event)}>
      <fieldset
        disabled={!!busy}
        className="grid min-w-0 grid-cols-[minmax(340px,42%)_minmax(0,1fr)] gap-8"
      >
        <ServiceFields
          draft={draft}
          update={update}
          hasKey={saved.hasKey}
          changedAddress={actions.changedAddress}
          local={actions.local}
          models={models}
          canRead={actions.canRead}
          reading={busy === "models"}
          readModels={() => void readModels()}
        />
        <GenerationFields draft={draft} update={update} defaultPrompt={saved.defaultPrompt} />
      </fieldset>
      <div className="mt-5 flex items-center gap-3 border-t border-line pt-4">
        {error || actions.issue ? (
          <p role="alert" className="min-w-0 break-all text-danger">
            {error || actions.issue}
          </p>
        ) : (
          <p role="status" className="text-muted">
            {actions.changed
              ? "有未保存的修改，请先保存再读取模型列表。"
              : saved.ready
                ? "已配置。到商品页勾选缺少标题的款式，确认后才会请求生成。"
                : actions.canRead
                  ? "请填写支持图片输入的模型，或从服务读取模型列表。"
                  : "请先填写并保存密钥，模型名称可以稍后选择。"}
          </p>
        )}
        <div className="ml-auto flex shrink-0 gap-2">
          <Button disabled={!!busy || !actions.changed} onClick={() => update(titleDraft(saved))}>
            还原修改
          </Button>
          <Button type="submit" variant="primary" disabled={!!busy || !actions.canSave}>
            {busy === "save" ? "正在保存" : "保存设置"}
          </Button>
        </div>
      </div>
    </form>
  );
}

function ServiceFields({
  draft,
  update,
  hasKey,
  changedAddress,
  local,
  models,
  canRead,
  reading,
  readModels,
}: ServiceProps) {
  const [manual, setManual] = useState(false);
  const options = models?.length ? models : null;
  const keepKey = hasKey && !changedAddress && !draft.clearKey;
  return (
    <section className="min-w-0 space-y-3">
      <h2 className="text-[15px] font-semibold text-ink">标题服务</h2>
      <Field label="API 基础地址" hint={local ? "本机服务可不填密钥" : "远程服务需使用 HTTPS"}>
        {(id) => (
          <TextInput
            id={id}
            value={draft.baseUrl}
            placeholder="https://api.openai.com/v1"
            autoComplete="off"
            onChange={(event) => update({ baseUrl: event.target.value, apiKey: "" })}
          />
        )}
      </Field>
      <Field label="请求协议">
        {(id) => (
          <Select
            id={id}
            value={draft.protocol}
            onChange={(event) =>
              update({ protocol: event.target.value === "chat" ? "chat" : "responses" })
            }
          >
            <option value="responses">Responses</option>
            <option value="chat">Chat Completions</option>
          </Select>
        )}
      </Field>
      <Field
        label="API 密钥"
        hint={
          hasKey ? (
            <label className="flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                className="accent-accent"
                checked={draft.clearKey}
                onChange={(event) => update({ clearKey: event.target.checked, apiKey: "" })}
              />
              保存时清除密钥
            </label>
          ) : (
            "加密保存在本机"
          )
        }
      >
        {(id) => (
          <TextInput
            id={id}
            type="password"
            autoComplete="new-password"
            disabled={draft.clearKey}
            value={draft.apiKey}
            placeholder={
              draft.clearKey
                ? "保存后清除已存密钥"
                : keepKey
                  ? "已加密保存，留空不修改"
                  : "填写当前服务的密钥"
            }
            onChange={(event) => update({ apiKey: event.target.value })}
          />
        )}
      </Field>
      <div>
        <Field
          label="视觉模型"
          hint={
            options ? (
              <button
                type="button"
                className="text-accent hover:underline"
                onClick={() => setManual(!manual)}
              >
                {manual ? "从列表选择" : "手动填写"}
              </button>
            ) : (
              "需支持图片输入"
            )
          }
        >
          {(id) => (
            <div className="flex gap-2">
              {options && !manual ? (
                <Select
                  id={id}
                  className="min-w-0 truncate"
                  value={draft.model}
                  onChange={(event) => update({ model: event.target.value })}
                >
                  {!options.includes(draft.model) && (
                    <option disabled value={draft.model}>
                      {draft.model || "请选择视觉模型"}
                    </option>
                  )}
                  {options.map((model) => (
                    <option key={model} value={model}>
                      {model}
                    </option>
                  ))}
                </Select>
              ) : (
                <TextInput
                  id={id}
                  className="min-w-0"
                  value={draft.model}
                  placeholder="输入模型名称，或保存后读取列表"
                  onChange={(event) => update({ model: event.target.value })}
                />
              )}
              <Button
                disabled={!canRead || reading}
                onClick={() => {
                  setManual(false);
                  readModels();
                }}
              >
                {reading ? "读取中…" : "读取模型"}
              </Button>
            </div>
          )}
        </Field>
        <p role="status" className="mt-1.5 text-xs text-muted">
          {options
            ? `已读取 ${options.length} 个模型，请确认所选模型支持图片输入。`
            : models
              ? "没有可选模型，请手动填写。"
              : "读取列表只访问已保存的服务，不发送图片。"}
        </p>
      </div>
    </section>
  );
}

function GenerationFields({
  draft,
  update,
  defaultPrompt,
}: SectionProps & { defaultPrompt: string }) {
  return (
    <section className="min-w-0 space-y-3 border-l border-line pl-8">
      <h2 className="text-[15px] font-semibold text-ink">生成规则</h2>
      <div className="grid grid-cols-2 gap-4">
        <Field label="标题长度上限" hint={`1–${TITLE_MAX_LENGTH} 字符`}>
          {(id) => (
            <TextInput
              id={id}
              type="number"
              min={1}
              max={TITLE_MAX_LENGTH}
              value={draft.maxLength}
              onChange={(event) => update({ maxLength: event.target.value })}
            />
          )}
        </Field>
        <Field label="每批请求上限" hint={`1–${MAX_BATCH} 次`}>
          {(id) => (
            <TextInput
              id={id}
              type="number"
              min={1}
              max={MAX_BATCH}
              value={draft.batchLimit}
              onChange={(event) => update({ batchLimit: event.target.value })}
            />
          )}
        </Field>
      </div>
      <Field
        label="生成提示词"
        hint={
          <span className="flex items-center gap-3">
            {Array.from(draft.prompt).length} / {MAX_PROMPT}
            <button
              type="button"
              className="text-accent hover:underline disabled:text-muted"
              disabled={draft.prompt === defaultPrompt}
              onClick={() => update({ prompt: defaultPrompt })}
            >
              恢复默认
            </button>
          </span>
        }
      >
        {(id) => (
          <TextArea
            id={id}
            className="block h-36"
            value={draft.prompt}
            onChange={(event) => update({ prompt: event.target.value })}
          />
        )}
      </Field>
      <p className="text-xs leading-5 text-muted">
        确认生成后，每款只发送去除元数据的首图缩略图和提示词。
        <span className="text-attention">服务商可能按次收费。</span>
        请在商品页核对生成结果，确认后再写入。
      </p>
    </section>
  );
}
