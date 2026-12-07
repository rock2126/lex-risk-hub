-- Archive these managed feeds outside the selectable workspaces. Historical records retain their source IDs.
UPDATE risk_source SET active=FALSE, mode='RETIRED', revision=revision+1
WHERE mode='LIVE' AND intake='managed' AND id IN (101,102);
