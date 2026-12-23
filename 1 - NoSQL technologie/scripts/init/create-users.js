async function createMongoUser(connection, account) {
    await admin(connection, {
        createUser: account.user,
        pwd: account.password,
        roles: account.roles,
        mechanisms: ["SCRAM-SHA-256"],
        writeConcern: {w: "majority", wtimeout: 8000},
    }, `Create user ${account.user}`);
}

async function openAdmin(hosts, account, options) {
    const connection = await openMongo(hosts, {...options, account});
    return await authenticate(connection, account);
}

async function ensureFirstUser(hosts, account, local, {connectionOptions, canBootstrap} = {}) {
    try {
        return await waitFor(`Connect as ${account.user}`,
            async () => await openAdmin(hosts, account, connectionOptions));
    } catch (error) {
        if (!isAuthenticationFailure(error)) {
            throw error;
        }
    }

    // Only the server's localhost exception can authorize this first-user command.
    // Failed authentication never authorizes or proves that the scope is empty.
    if (canBootstrap) {
        await canBootstrap();
    }
    try {
        await createMongoUser(local, account);
    } catch (error) {
        if (error.code === 13 || error.codeName === "Unauthorized") {
            throw failure(`Local bootstrap refused for ${account.user}; verify retained credentials and state`, error);
        }
        if (!isTransient(error) && error.codeName !== "UserAlreadyExists") {
            throw error;
        }
        // A lost response can follow a successful majority write.
    }
    return await waitFor(`Verify first user ${account.user}`, async () => {
        try {
            return await openAdmin(hosts, account, connectionOptions);
        } catch (error) {
            if (isAuthenticationFailure(error)) {
                return false;
            }
            throw error;
        }
    });
}

async function ensureUser(adminConnection, hosts, account, options) {
    await waitFor(`Ensure user ${account.user}`, async () => {
        const result = await admin(adminConnection, {usersInfo: {user: account.user, db: "admin"}},
            `Read user ${account.user}`);
        if (result.users.length === 0) {
            await createMongoUser(adminConnection, account);
        }
        await openAdmin(hosts, account, options);
        return true;
    });
}
