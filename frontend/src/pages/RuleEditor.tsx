import { App, Checkbox, Form, Input, InputNumber, Modal, Select } from "antd";
import { useState } from "react";
import { messageOf, useResource, write } from "../api/client";
import type { Rule, RuleField, RuleSchema, Source } from "../api/types";
import { priorities } from "../catalog";
import { Failure } from "../components/Results";
import RuleScopeInput, { type ScopeDirectory } from "./RuleScopeInput";
import RuleHelp from "../components/RuleHelp";
import { language, t } from "../i18n/locale";
import {
  fieldUnit,
  ruleMeaning,
  scopeFields,
  visibleScopes,
} from "./ruleMeaning";

const options = (values: Record<string, string>) =>
  Object.entries(values).map(([value, label]) => ({ value, label }));

function FieldInput({ field }: { field: RuleField }) {
  const caption = language === "en" ? field.labelEn : field.labelZh;
  const help = language === "en" ? field.helpEn : field.helpZh;
  const placeholder =
    (language === "en" ? field.placeholderEn : field.placeholderZh) ??
    undefined;
  const base = {
    name: ["params", field.key],
    label: (
      <span className="rule-with-help">
        {caption}
        {help && <RuleHelp name={caption} text={help} />}
      </span>
    ),
  };
  if (field.type === "bool")
    return (
      <Form.Item {...base} valuePropName="checked">
        <Checkbox />
      </Form.Item>
    );
  const required = field.required && field.type !== "string";
  const item = { ...base, rules: [{ required }] };
  if (["int", "number"].includes(field.type))
    return (
      <Form.Item {...item}>
        <InputNumber
          placeholder={placeholder}
          suffix={fieldUnit(field)}
          min={field.min ?? undefined}
          max={field.max ?? undefined}
          precision={field.type === "int" ? 0 : undefined}
        />
      </Form.Item>
    );
  if (field.type === "enum" || field.type === "enumMulti")
    return (
      <Form.Item {...item}>
        <Select
          mode={field.type === "enumMulti" ? "multiple" : undefined}
          options={field.options?.map((o) => ({
            value: o.value,
            label: language === "en" ? o.labelEn : o.labelZh,
          }))}
        />
      </Form.Item>
    );
  if (field.type === "stringList")
    return (
      <Form.Item {...item}>
        <Select
          placeholder={placeholder}
          mode="tags"
          tokenSeparators={[",", "，"]}
        />
      </Form.Item>
    );
  return (
    <Form.Item {...item}>
      <Input placeholder={placeholder} />
    </Form.Item>
  );
}

export default function RuleEditor({
  rule,
  schema,
  sources,
  done,
  close,
}: {
  rule: Rule;
  schema: RuleSchema;
  sources: Source[];
  done: () => void;
  close: () => void;
}) {
  const { modal } = App.useApp();
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [form] = Form.useForm<Rule>();
  const source = Form.useWatch("dataSourceId", form) ?? rule.dataSourceId;
  const params = Form.useWatch("params", form) ?? rule.params;
  const enabled = Form.useWatch("enabled", form) ?? rule.enabled;
  const scopeSymbols = Form.useWatch("scopeSymbols", form) ?? rule.scopeSymbols;
  const currencies: string[] =
    Form.useWatch("scopeCurrencies", form) ?? rule.scopeCurrencies ?? [];
  const directory = useResource<ScopeDirectory>(
    source && rule.sourceActive !== false ? "/rules/scope-options?source=" + source : null,
  );
  const includes = currencies.filter((value) => !value.startsWith("!"));
  const groups =
    directory.data?.groups.filter(
      ({ currency }) =>
        (!currency || !includes.length || includes.includes(currency)) &&
        !currencies.includes("!" + currency),
    ) ?? [];
  const choices = {
    groups: [...new Set(groups.map((group) => group.name))],
    symbols: directory.data?.symbols ?? [],
    currencies: directory.data?.currencies ?? [],
    logins: [],
  };
  const requirements = useResource<Record<string, string>>(
    source ? "/rules/source-requirements?source=" + source : null,
  );
  const requirement = requirements.data?.[String(schema.type)];
  async function save(input: Rule) {
    setBusy(true);
    setError("");
    try {
      await write(
        rule.id ? `/rules/${rule.id}?revision=${rule.revision}` : "/rules",
        rule.id ? "PUT" : "POST",
        { ...rule, ...input, type: schema.type },
      );
      done();
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      open
      className="rule-editor"
      width={820}
      title={
        <span className="rule-with-help">
          {rule.id ? t("编辑规则") : t("新建规则")} ·{" "}
          {language === "en" ? schema.nameEn : schema.nameZh}
          <RuleHelp
            name={t(schema.nameZh)}
            text={ruleMeaning(schema, { params, scopeSymbols })}
          />
        </span>
      }
      onCancel={() => {
        if (busy) return;
        if (!dirty) return close();
        modal.confirm({
          title: t("放弃未保存的修改？"),
          okText: t("放弃"),
          cancelText: t("继续编辑"),
          onOk: close,
        });
      }}
      confirmLoading={busy}
      onOk={() => form.submit()}
      okText={t("保存规则")}
      cancelText={t("取消")}
    >
      <Failure error={error || requirements.error} />
      {rule.sourceActive === false && <p role="status">{t("关联数据源已停用")}</p>}
      <Form
        form={form}
        layout="vertical"
        initialValues={rule}
        onFinish={save}
        onValuesChange={() => setDirty(true)}
      >
        <section className="rule-meaning" aria-live="polite">
          <strong>{t("当前规则逻辑")}</strong>
          <p>{ruleMeaning(schema, { params, scopeSymbols })}</p>
        </section>
        <Form.Item
          name="name"
          label={t("规则名称")}
          rules={[{ required: true, whitespace: true, max: 200 }]}
        >
          <Input />
        </Form.Item>
        <div className="form-grid">
          <Form.Item
            name="dataSourceId"
            label={t("数据源")}
            rules={[{ required: true }]}
          >
            <Select
              disabled={Boolean(rule.id)}
              options={rule.sourceActive === false
                ? [{ label: rule.dataSourceName ?? String(rule.dataSourceId), value: rule.dataSourceId }]
                : sources.map((s) => ({
                label: s.name + " · " + s.platform,
                value: s.id,
              }))}
            />
          </Form.Item>
          <Form.Item name="priority" label={t("优先级")}>
            <Select options={options(priorities)} />
          </Form.Item>
        </div>
        <h3>{t("触发条件")}</h3>
        <div className="form-grid">
          {schema.fields.map((field) => (
            <FieldInput key={field.key} field={field} />
          ))}
        </div>
        <h3>{t("适用范围")}</h3>
        <Failure error={directory.error} retry={directory.reload} />
        <p className="rule-hint">
          {t("留空表示全部。以 ! 开头可排除匹配项，例如 !USD。")}
        </p>
        <div className="form-grid">
          {visibleScopes(schema, rule).map((dimension) => {
            const { name, label } = scopeFields[dimension];
            return (
              <Form.Item key={name} name={name} label={label}>
                <RuleScopeInput
                  choices={choices[dimension]}
                  categories={
                    dimension === "symbols"
                      ? directory.data?.symbolCategories
                      : dimension === "groups"
                        ? Object.fromEntries(
                            choices.groups.map((s) => [
                              s,
                              s.split("\\").slice(0, -1).join("\\"),
                            ]),
                          )
                        : undefined
                  }
                />
              </Form.Item>
            );
          })}
        </div>
        <div className="form-grid">
          <Form.Item
            rules={[{ required: true }]}
            name="reportIntervalSec"
            label={t("提醒间隔（秒）")}
          >
            <InputNumber min={0} precision={0} />
          </Form.Item>
          <Form.Item
            rules={[{ required: true }]}
            name="maxRemindCount"
            label={t("最大提醒次数（0 表示不限）")}
          >
            <InputNumber min={0} precision={0} />
          </Form.Item>
        </div>
        <Form.Item name="resetOnValueChange" valuePropName="checked">
          <Checkbox>{t("指标变化时重置提醒计数")}</Checkbox>
        </Form.Item>
        <Form.Item name="enabled" valuePropName="checked">
          <Checkbox disabled={Boolean(requirement) && !enabled}>
            {t("启用规则")}
          </Checkbox>
        </Form.Item>
        {requirement && <p>{t(requirement)}</p>}
      </Form>
    </Modal>
  );
}
