import { Button, Form, Modal, Select } from "antd";
import { useState } from "react";
import { messageOf, useResource, write } from "../../api/client";
import { Failure } from "../../components/Results";
import { t } from "../../i18n/locale";
import type { RuleSchema, Source } from "../../api/types";
import type { Company } from "./Companies";

interface Scope {
  revision: number;
  companyId: number | null;
  sourceIds: number[];
  ruleTypes: number[];
}

export default function CompanyAccess({
  id,
  close,
  saved,
}: {
  id: number;
  close: () => void;
  saved: () => void;
}) {
  const endpoint = "/users/" + id + "/company-access";
  const scope = useResource<Scope>(endpoint);
  const companies = useResource<Company[]>("/admin/companies");
  const [form] = Form.useForm<Scope>();
  const selected = Form.useWatch("companyId", form);
  const company = companies.data?.find((c) => c.id === selected);
  const sources = useResource<Source[]>("/sources/options");
  const schemas = useResource<RuleSchema[]>("/rules/schemas");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save(values: Scope) {
    if (!scope.data) return;
    setBusy(true);
    try {
      await write(endpoint, "PUT", {
        ...values,
        companyId: values.companyId ?? null,
        sourceIds: values.companyId ? values.sourceIds : [],
        ruleTypes: values.companyId ? values.ruleTypes : [],
        revision: scope.data.revision,
      });
      saved();
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal open onCancel={close} footer={null} title={t("公司数据权限")}>
      <Failure
        error={
          error ||
          scope.error ||
          companies.error ||
          sources.error ||
          schemas.error
        }
      />
      {scope.data && (
        <Form form={form} initialValues={scope.data} layout="vertical" onFinish={save} disabled={busy}>
          <Form.Item name="companyId" label={t("公司")}>
            <Select
              allowClear
              onChange={() => form.setFieldsValue({ sourceIds: [], ruleTypes: [] })}
              options={companies.data
                ?.filter((c) => c.active && c.products.includes("RG"))
                .map((c) => ({ value: c.id, label: c.name }))}
            />
          </Form.Item>
          <Form.Item name="sourceIds" label={t("授权数据源")}>
            <Select
              mode="multiple"
              disabled={!company || busy}
              options={sources.data?.filter((s) => company?.platforms.includes(s.platform)).map((s) => ({
                value: s.id,
                label: s.name,
              }))}
            />
          </Form.Item>
          <Form.Item name="ruleTypes" label={t("授权规则类型")}>
            <Select
              mode="multiple"
              disabled={!company || busy}
              options={schemas.data?.map((s) => ({
                value: s.type,
                label: t(s.nameZh),
              }))}
            />
          </Form.Item>
          <p>
            {t(
              "数据源首次分配后归该公司独占。用户只能查看所选数据源和规则类型的记录。",
            )}
          </p>
          <Button loading={busy} type="primary" htmlType="submit">
            {t("保存")}
          </Button>
        </Form>
      )}
    </Modal>
  );
}
