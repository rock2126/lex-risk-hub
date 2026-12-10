import {
  CodeOutlined,
  CrownOutlined,
  LineChartOutlined,
  SafetyCertificateOutlined,
  TeamOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { Avatar } from "antd";
import type { ReactNode } from "react";

interface RoleStyle {
  icon: ReactNode;
  color: string;
  background: string;
}

const styles: Record<string, RoleStyle> = {
  ADMIN: {
    icon: <SafetyCertificateOutlined />,
    color: "#a855f7",
    background: "rgba(168, 85, 247, 0.16)",
  },
  BOSS: {
    icon: <CrownOutlined />,
    color: "#f59e0b",
    background: "rgba(245, 158, 11, 0.16)",
  },
  DEVELOPER: {
    icon: <CodeOutlined />,
    color: "#0ea5e9",
    background: "rgba(14, 165, 233, 0.16)",
  },
  OPERATOR: {
    icon: <LineChartOutlined />,
    color: "#10b981",
    background: "rgba(16, 185, 129, 0.16)",
  },
  GUEST: {
    icon: <UserOutlined />,
    color: "#64748b",
    background: "rgba(100, 116, 139, 0.18)",
  },
};

const fallback: RoleStyle = {
  icon: <TeamOutlined />,
  color: "#4f8cff",
  background: "rgba(79, 140, 255, 0.16)",
};

export default function RoleAvatar({
  role,
  size = 24,
}: {
  role?: string;
  size?: number;
}) {
  const style = (role && styles[role]) || fallback;
  return (
    <Avatar
      size={size}
      icon={style.icon}
      style={{
        flex: "none",
        color: style.color,
        backgroundColor: style.background,
        border: `1px solid ${style.color}44`,
      }}
    />
  );
}
