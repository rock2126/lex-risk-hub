import {
  DashboardOutlined,
  UnorderedListOutlined,
  QuestionCircleOutlined,
} from "@ant-design/icons";
import type { ReactNode } from "react";
import { dataMode } from "../api/mode";
import { NavigationIcon } from "../components/NavigationIcon";
import { tradingPageDescription } from "../components/TradingPageTitle";
import { language } from "../i18n/locale";
import guide from "./supportGuide.json";
import "./support.css";

const en = language === "en";
const sections = {
  quick: {
    icon: <DashboardOutlined aria-hidden />,
    label: en ? "Quick Start" : "快速上手",
  },
  pages: {
    icon: <UnorderedListOutlined aria-hidden />,
    label: en ? "Page Guide" : "逐页功能介绍",
  },
  faq: {
    icon: <QuestionCircleOutlined aria-hidden />,
    label: en ? "FAQ" : "常见问题",
  },
};

function Section({
  id,
  hint,
  children,
}: {
  id: keyof typeof sections;
  hint: string;
  children: ReactNode;
}) {
  return (
    <section
      id={`support-${id}`}
      className="support-card"
      aria-labelledby={`support-title-${id}`}
    >
      <div className="support-section-heading">
        <h2 id={`support-title-${id}`}>
          {sections[id].icon} {sections[id].label}
        </h2>
        <span>{hint}</span>
      </div>
      <div className="support-body">{children}</div>
    </section>
  );
}

function jump(id: string) {
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.getElementById(`support-${id}`)?.scrollIntoView({
    block: "start",
    behavior: reduced ? "instant" : "smooth",
  });
}

export default function Support({ routes }: { routes: string[] }) {
  const pages = guide.pages.filter((page) => routes.includes(page.route));
  return (
    <div className="support-page">
      <div className="support-heading">
        <h1>{en ? "Help" : "帮助"}</h1>
        <span>{en ? "User Guide · FAQ" : "使用指南 · 常见问题"}</span>
      </div>
      <nav
        className="support-card support-jumps"
        aria-label={en ? "Support sections" : "支持章节"}
      >
        {Object.entries(sections).map(([id, { icon, label }]) => (
          <button
            key={id}
            type="button"
            aria-controls={`support-${id}`}
            onClick={() => jump(id)}
          >
            {icon} {label}
          </button>
        ))}
      </nav>
      <Section
        id="quick"
        hint={en ? "First time here? Start with these" : "第一次使用看这里"}
      >
        <ul>
          {guide.quick.map((item) => (
            <li key={item.en.h}>
              <strong>
                {item[language].h}
                {en ? ": " : "："}
              </strong>
              {item[language].b}
            </li>
          ))}
        </ul>
      </Section>
      <Section
        id="pages"
        hint={
          en
            ? `In left-navigation order · ${pages.length} pages (shown per your role)`
            : `按左侧导航顺序 · 共 ${pages.length} 页（按权限显示）`
        }
      >
        {pages.map((page) => {
          const description =
            dataMode() === "live"
              ? tradingPageDescription(page.route)
              : page[language].desc;
          return (
            <article key={page.route}>
              <h3>
                <NavigationIcon route={page.route} /> {page[language].name}
                <small>
                  #/{page.route} · {page[en ? "zh" : "en"].name}
                </small>
              </h3>
              <p>
                {description
                  ?.split("`")
                  .map((part, i) =>
                    i % 2 ? <code key={i}>{part}</code> : part,
                  )}
              </p>
            </article>
          );
        })}
      </Section>
      <Section
        id="faq"
        hint={en ? "Click a question to expand" : "点击问题展开"}
      >
        {guide.faq.map((item) => (
          <details key={item.en.q}>
            <summary>{item[language].q}</summary>
            <p>{item[language].a}</p>
          </details>
        ))}
      </Section>
      <p className="support-footer">
        {en
          ? "For any question, please contact us."
          : "如有任何疑问，请联系我们。"}
      </p>
    </div>
  );
}
