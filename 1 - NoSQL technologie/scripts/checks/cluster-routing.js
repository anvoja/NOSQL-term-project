function explainShards(result) {
    const plan = result.queryPlanner.winningPlan;
    const stats = result.executionStats;
    const plans = (plan.queryPlan ?? plan).shards ?? [];
    const execution = stats.executionStages.shards ?? [];
    requireState(plans.length > 0 && plans.length === execution.length, "A mongos explain with per-shard results is required");
    const shards = plans.map(item => {
        const row = execution.find(other => other.shardName === item.shardName);
        requireState(row, `Missing execution statistics for ${item.shardName}`);
        const stages = new Set();
        const indexes = new Set();
        function visit(node) {
            if (node && typeof node === "object") {
                if (node.stage) stages.add(node.stage);
                if (node.indexName) indexes.add(node.indexName);
                Object.values(node).forEach(visit);
            }
        }
        visit(item.winningPlan.queryPlan ?? item.winningPlan);
        return {shard: item.shardName, stages: [...stages], indexes: [...indexes],
            nReturned: row.nReturned, documentsExamined: row.totalDocsExamined, keysExamined: row.totalKeysExamined};
    }).sort((a, b) => a.shard.localeCompare(b.shard));
    return {routerStage: stats.executionStages.stage, targetedShards: shards.length, shards,
        nReturned: stats.nReturned, documentsExamined: stats.totalDocsExamined,
        keysExamined: stats.totalKeysExamined, winningPlan: plan};
}

function clusterMonitor() {
    return userAccount("cluster_monitor", "MONGO_CLUSTER_MONITOR_PASSWORD", [adminRole("clusterMonitor")]);
}
