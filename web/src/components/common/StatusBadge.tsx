import React from 'react';
import { getSeverityBadge, getVerificationBadge } from '../../utils/format';

interface SeverityBadgeProps {
  level?: string;
  style?: React.CSSProperties;
}

export const SeverityBadge: React.FC<SeverityBadgeProps> = ({ level, style }) => {
  const sev = getSeverityBadge(level);
  return (
    <span className={`badge ${sev.cls}`} style={style}>
      {sev.text}
    </span>
  );
};

interface VerificationBadgeProps {
  status?: string;
  style?: React.CSSProperties;
}

export const VerificationBadge: React.FC<VerificationBadgeProps> = ({ status, style }) => {
  const ver = getVerificationBadge(status);
  return (
    <span className={`badge ${ver.cls}`} style={style}>
      {ver.text}
    </span>
  );
};
