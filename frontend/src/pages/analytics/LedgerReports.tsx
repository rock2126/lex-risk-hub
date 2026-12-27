import { Form, Input, Select, Spin, Button } from "antd";
import { useState } from "react";
import { useResource } from "../../api/client";
import type { Section } from "../../api/types";
import SectionView from "../../components/ReportSection";
import { Failure } from "../../components/Results";
import { t } from "../../i18n/locale";
import "./endOfDay.css";

interface Day {
  day: string;
  platform: string;
  server: string;
}

const allServers = { value: "", label: t("全部服务器") };
const books = [
  ["a", "A 仓"],
  ["b", "B 仓"],
  ["hybrid", "Hybrid"],
  ["unruled", "未分配"],
].map(([value, label]) => ({ value, label: t(label) }));

export function EndOfDay({ section }: { section: Section }) {
  const days = useResource<Day[]>("/reports/hub-eodpos/snapshot-days");
  const [platform, setPlatform] = useState("");
  const [date, setDate] = useState("");
  const [server, setServer] = useState("");
  const [scope, setScope] = useState({ group: "", groups: "", book: "" });
  const records = days.data ?? [];

  const platforms = [...new Set(records.map((d) => d.platform))];
  const currentPlatform = platform || platforms[0] || "";
  const available = records.filter((d) => d.platform === currentPlatform);
  const dates = [...new Set(available.map((d) => d.day))];
  const day = dates.includes(date) ? date : (dates[0] ?? "");
  const servers = available.filter((d) => d.day === day).map((d) => d.server);
  const currentServer = servers.includes(server) ? server : "";
  const fixed = {
    from: day,
    to: day,
    platform: currentPlatform,
    server: currentServer,
    ...scope,
  };

  return (
    <div className="eod-report">
      <Failure error={days.error} retry={days.reload} />
      <div className="dealer-query">
        <label>
          {t("平台")}
          <Select
            aria-label={t("平台")}
            value={currentPlatform}
            onChange={setPlatform}
            options={platforms.map((value) => ({
              value,
              label: value.toUpperCase(),
            }))}
          />
        </label>
        <label>
          {t("日切日期")}
          <Select
            aria-label={t("日切日期")}
            value={day}
            onChange={setDate}
            options={dates.map((value) => ({ value, label: value }))}
          />
        </label>
        <label>
          {t("服务器")}
          <Select
            aria-label={t("服务器")}
            value={currentServer}
            onChange={setServer}
            options={[
              allServers,
              ...servers.map((value) => ({ value, label: value })),
            ]}
          />
        </label>
        <Form
          className="eod-scope"
          layout="vertical"
          onFinish={(values) =>
            setScope({
              group: values.group?.trim() ?? "",
              groups: values.groups?.trim() ?? "",
              book: values.book ?? "",
            })
          }
        >
          <Form.Item name="group" label={t("账户组掩码")}>
            <Input allowClear placeholder={t("* 或 ?")} />
          </Form.Item>
          <Form.Item name="groups" label={t("指定账户组")}>
            <Input allowClear placeholder={t("多项用逗号分隔")} />
          </Form.Item>
          <Form.Item name="book" label={t("A/B 分仓")}>
            <Select allowClear options={books} />
          </Form.Item>
          <Button htmlType="submit" type="primary">
            {t("查询")}
          </Button>
        </Form>
      </div>
      {days.loading ? (
        <Spin />
      ) : (
        <SectionView
          key={JSON.stringify(fixed)}
          enabled={!!day}
          section={section}
          fixed={fixed}
        />
      )}
    </div>
  );
}
