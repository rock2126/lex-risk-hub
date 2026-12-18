import {
  App,
  Button,
  Empty,
  Input,
  Pagination,
  Popconfirm,
  Select,
  Space,
  Spin,
} from "antd";
import { useState } from "react";
import { dataMode } from "../api/mode";
import { messageOf, useResource, write } from "../api/client";
import type { Rule, RuleSchema, Source } from "../api/types";
import { Failure } from "../components/Results";
import RuleHelp from "../components/RuleHelp";
import { language, t } from "../i18n/locale";
import RuleCard from "./RuleCard";
import RuleEditor from "./RuleEditor";
import RuleRecentAlerts from "./RuleRecentAlerts";
import RuleCloneDialog from "./RuleCloneDialog";
import { rulePurpose } from "./rulePurpose";
import { ruleMeaning } from "./ruleMeaning";
import "./rules.css";

export default function Rules({
  list,
  schemas,
  editable,
  requestedType,
  showAlerts,
}: {
  list: ReturnType<typeof useResource<Rule[]>>;
  schemas: ReturnType<typeof useResource<RuleSchema[]>>;
  editable: boolean;
  requestedType: number;
  showAlerts: boolean;
}) {
  const sourceList = useResource<Source[]>("/sources/options");
  const type =
    schemas.data && !schemas.data.some((s) => s.type === requestedType)
      ? (schemas.data[0]?.type ?? 1)
      : requestedType;
  const [editor, setEditor] = useState<Rule>();
  const [clone, setClone] = useState<{ rule?: Rule }>();
  const [search, setSearch] = useState("");
  const [sourceFilter, setSourceFilter] = useState<number>();
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const schema = schemas.data?.find((item) => item.type === type);
  const { message } = App.useApp();
  const sources = sourceList.data || [];
  const eligibleSources = sources.filter(
    (s) => schema?.slug !== "slippage-asymmetry" || s.platform === "MT5",
  );
  const filtered = (list.data || []).filter(
    (r) =>
      r.type === type &&
      (!sourceFilter || r.dataSourceId === sourceFilter) &&
      r.name.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()),
  );
  const currentPage = Math.min(
    page,
    Math.max(1, Math.ceil(filtered.length / pageSize)),
  );
  function create() {
    if (!schema) return;
    setEditor({
      type,
      dataSourceId:
        eligibleSources.find((s) => s.id === sourceFilter)?.id ??
        eligibleSources.find((s) => s.id === 103)?.id ??
        eligibleSources[0]?.id,
      enabled: false,
      name: language === "en" ? schema.nameEn : schema.nameZh,
      priority: "medium",
      scopeGroups: [],
      scopeSymbols: [],
      scopeCurrencies: [],
      scopeLogins: [],
      params: Object.fromEntries(
        schema.fields.map((field) => {
          // The prototype's Demo company configures these Hub suffixes in its new-rule form.
          if (field.format === "hubCoreSuffixes" && dataMode() === "demo")
            return [field.key, ["b", "j", "m", "n", "r"]];
          return [
            field.key,
            field.default ?? (field.type === "stringList" ? [] : null),
          ];
        }),
      ),
      ...schema.throttle,
    });
  }
  async function change(row: Rule, remove = false) {
    try {
      await write(
        `/rules/${row.id}?revision=${row.revision}`,
        remove ? "DELETE" : "PUT",
        remove ? undefined : { ...row, enabled: !row.enabled },
      );
      list.reload();
    } catch (e) {
      message.error(messageOf(e));
    }
  }
  return (
    <>
      <div className="heading">
        <div className="page-introduction">
          <div className="rule-title-line">
            <h1>
              {schema
                ? language === "en"
                  ? schema.nameEn
                  : schema.nameZh
                : t("风控规则")}
            </h1>
            {schema && (
              <RuleHelp name={t(schema.nameZh)} text={ruleMeaning(schema)} />
            )}
          </div>
          {schema && (
            <p>
              {rulePurpose(schema.slug) ?? ruleMeaning(schema)}
            </p>
          )}
        </div>
      </div>
      <Failure error={schemas.error || sourceList.error || list.error} />
      <div className="panel">
        <div className="table-toolbar rule-toolbar">
          <span className="rule-with-help">
            <Select
              aria-label={t("规则类型")}
              showSearch
              optionFilterProp="label"
              value={type}
              onChange={(id) => {
                location.hash = "/rules?type=" + id;
              }}
              style={{ minWidth: 240 }}
              options={schemas.data?.map((s) => ({
                value: s.type,
                label: t(s.nameZh),
              }))}
            />
          </span>
          <Input
            allowClear
            placeholder={t("规则名称")}
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            style={{ width: 180 }}
          />
          <Select
            aria-label={t("数据源")}
            value={sourceFilter ?? 0}
            onChange={(id) => {
              setSourceFilter(id || undefined);
              setPage(1);
            }}
            options={[{ value: 0, label: t("全部数据源") }, ...sources.map((s) => ({ value: s.id, label: s.name + " (" + s.platform + ")" }))]}
            style={{ minWidth: 140 }}
          />
          <Button onClick={list.reload}>{t("刷新")}</Button>
          {editable && (
            <>
              <Button
                type="primary"
                onClick={create}
                disabled={!schema || !eligibleSources.length}
              >
                {t("新建规则")}
              </Button>
              <Button onClick={() => setClone({})}>{t("批量复制规则")}</Button>
            </>
          )}
        </div>
      </div>
      <Spin spinning={list.loading || schemas.loading}>
        <div className="rule-cards">
          {schema &&
            filtered
              .slice((currentPage - 1) * pageSize, currentPage * pageSize)
              .map((rule) => (
                <RuleCard
                  key={rule.id}
                  rule={rule}
                  schema={schema}
                  source={sources.find((s) => s.id === rule.dataSourceId)}
                  actions={
                    editable && (
                      <Space wrap size="small">
                        <Button size="small" onClick={() => change(rule)}
                          disabled={!rule.enabled && Boolean(rule.unavailableReason)}>
                          {rule.enabled ? t("停用") : t("启用")}
                        </Button>
                        <Button size="small" onClick={() => setEditor(rule)}>
                          {t("编辑")}
                        </Button>
                        <Popconfirm
                          title={t("删除这条规则？")}
                          onConfirm={() => change(rule, true)}
                        >
                          <Button size="small" danger>
                            {t("删除")}
                          </Button>
                        </Popconfirm>
                        <Button size="small" onClick={() => setClone({ rule })}>
                          {t("复制")}
                        </Button>
                      </Space>
                    )
                  }
                />
              ))}
        </div>
        {!list.loading && !filtered.length && !list.error && (
          <Empty description={t("暂无规则")} />
        )}
      </Spin>
      {filtered.length > 0 && (
        <Pagination
          className="rule-pager"
          current={currentPage}
          pageSize={pageSize}
          total={filtered.length}
          showSizeChanger
          onChange={(n, size) => {
            setPage(size === pageSize ? n : 1);
            setPageSize(size);
          }}
        />
      )}
      {showAlerts && <RuleRecentAlerts type={type} source={sourceFilter} />}
      {clone && (
        <RuleCloneDialog
          rule={clone.rule}
          sources={sources}
          close={() => setClone(undefined)}
          saved={() => {
            setClone(undefined);
            list.reload();
            message.success(t("已保存"));
          }}
        />
      )}
      {editor && schema && (
        <RuleEditor
          rule={editor}
          schema={schema}
          sources={eligibleSources}
          close={() => setEditor(undefined)}
          done={() => {
            setEditor(undefined);
            list.reload();
            message.success(t("已保存"));
          }}
        />
      )}
    </>
  );
}
