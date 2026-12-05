// English text for the workspace screens: opening diagrams, the projects list,
// publishing, sharing, access and the public share viewer. Other languages fall
// back to these until they are translated.
export const workspace = {
    lockedReason: {
        takenSelf:
            'This diagram is open for editing in another tab or window, so it is read-only here.',
        takenOther:
            '{{holder}} is editing this diagram, so it is read-only for you for now.',
        someoneElse: 'Someone else',
        unbound:
            'This diagram is not in a project, so it is read-only. Move it into a project to edit it.',
        lost: 'You no longer have access to this diagram on the server, so it is read-only.',
        viewerProject:
            'You have view-only access to {{project}}. Ask an admin for the Editor role to make changes.',
        viewerThis:
            'You have view-only access to this project. Ask an admin for the Editor role to make changes.',
        error: 'Could not reach the server, so this diagram is read-only for now.',
    },
    publishStatus: {
        notSynced: 'Not synced to server',
        notPublished: 'Not published',
        published: 'Published v{{version}}',
        publishedChanges: 'Published v{{version}}, unpublished changes',
    },
    shareLinks: {
        access: {
            anyone: 'Anyone with the link',
            signed_in: 'Signed-in users only',
            off: 'Switched off',
        },
        status: {
            active: 'Active',
            off: 'Off',
            expired: 'Expired',
            revoked: 'Revoked',
        },
        expiry: {
            revoked: 'Revoked {{when}}',
            never: 'Never expires',
            expired: 'Expired {{when}}',
            expires: 'Expires {{when}}',
        },
    },
    viewer: {
        unnamedTable: 'unnamed',
    },
    lastSaved: 'Saved {{when}}',
    diagramSummary: {
        table_one: '{{count}} table',
        table_other: '{{count}} tables',
        relationship_one: '{{count}} relationship',
        relationship_other: '{{count}} relationships',
    },
    accessBanner: {
        moveAria: 'Project to move this diagram into',
        choosePlaceholder: 'Choose a project…',
        move: 'Move into project',
        askAdmin: 'Ask an admin to add you to a project.',
        retry: 'Try again',
        takenHint:
            'They need to leave the diagram before you can continue working.',
        takenSelfHint:
            'Close the other tab or window to continue working here.',
        poke: 'Poke',
        poking: 'Poking…',
        pokeWaiting: 'Waiting for an answer…',
        pokeLoading: 'Loading…',
        pokeAgainIn: 'Poke again in {{time}}',
        pokeHint: 'Ask {{holder}} to step out of this diagram',
        pokeSent:
            'Request sent. Waiting for {{holder}} to answer… ({{seconds}} s)',
        pokeDeclined: 'Your request was rejected; please try again.',
        pokeUnanswered: '{{holder}} did not answer. Please try again.',
        pokeAccepted: '{{holder}} has stepped out. Loading the latest version…',
    },
    poke: {
        request: {
            title: '{{requester}} wants to edit this diagram',
            description:
                'They asked you to step out. If you agree, your latest changes are saved first and this diagram becomes read-only for you. If you decline, they are told so and you can keep working.',
            decline: 'Decline',
            agree: 'Agree and step out',
            saving: 'Saving…',
            failedTitle: 'Could not answer the request',
            saveFailedTitle: 'Your changes could not be saved',
            saveFailed:
                'You are still the editor of this diagram. Try again, or decline the request.',
        },
    },
    diagramAccess: {
        backToProjects: 'Back to projects',
        projectNotFound: 'Project not found',
        projectNotFoundDetail:
            'It does not exist, or you have not been added to it.',
        diagramNotFound: 'Diagram not found',
        diagramNotFoundDetail:
            'It is not in this project, or you do not have access to it.',
        openFailed: 'Could not open this diagram',
        retry: 'Try again',
        unpublished:
            'This diagram has not been published yet. Ask an editor to publish it.',
    },
    newDiagram: {
        defaultName: 'Untitled diagram',
        title: 'New diagram',
        description:
            'It will be created in {{project}}, and everyone assigned there can open it.',
        nameLabel: 'Diagram name',
        databaseType: 'Database type',
        creating: 'Creating…',
        create: 'Create diagram',
        import: 'Import from database…',
    },
    projectDiagrams: {
        empty: 'No diagrams in this project yet.',
        table: 'Diagrams',
        name: 'Name',
        createdBy: 'Created by',
        created: 'Created',
        lastModified: 'Last modified',
        tables: 'Tables',
        role: {
            owner: 'Admin',
            editor: 'Editor',
            viewer: 'Viewer',
        },
        savedHere: 'Saved in this browser',
        counts: '{{tables}}, {{relationships}}',
        actionsFor: 'Actions for {{title}}',
        open: 'Open',
        getLatestFromServer: 'Get latest from server',
        deleteForEveryone: 'Delete for everyone',
        deleteTitle: 'Delete this diagram?',
        discardTitle: 'Discard your local copy?',
        deleteDescription:
            '"{{title}}" will be deleted for everyone in the project. This cannot be undone.',
        discardDescription:
            'Changes to "{{title}}" that were not saved to the project are lost, and the latest version is downloaded.',
        cancel: 'Cancel',
        getLatest: 'Get latest',
    },
    projectOpen: {
        descriptionEdit:
            'Open a diagram from this project, or create a new one.',
        descriptionView: 'Open a diagram from this project.',
        searchPlaceholder: 'Search diagrams…',
        searchLabel: 'Search diagrams',
        noMatch: 'No diagrams match “{{query}}”.',
        cancel: 'Cancel',
        newDiagram: 'New diagram',
        openDiagram: 'Open diagram',
    },
    publish: {
        published: 'Published v{{version}}',
        failed: 'Publish failed',
        settingFailed: 'Could not change the setting',
        buttonAria: 'Publish. {{status}}',
        button: 'Publish',
        title: 'Publish diagram',
        description: '{{status}}. Viewers only see published versions.',
        note: 'Note (optional)',
        autoPublish: 'Auto-publish on every save',
    },
    listError: {
        retry: 'Try again',
    },
    autosave: {
        conflict: 'Someone else saved a newer version',
        overwriteTitle: 'Overwrite the saved version?',
        overwriteBody:
            'Your version replaces the newer one someone else saved. Their changes are lost.',
        overwriteCancel: 'Cancel',
        overwrite: 'Overwrite with mine',
        notSaved: 'Not saved',
        otherTab:
            'This diagram was changed in another tab. Reload the page to see the changes; saving here will replace them.',
        volatile:
            'This browser is blocking storage, so changes are not saved. Export your diagram before you leave.',
        storageFailed:
            'The browser database could not be set up, so your saved diagrams cannot be shown yet. Nothing was deleted.',
        storageRetry: 'Try again',
        loadFailed:
            'Could not load this diagram. It is still stored; this may be temporary.',
        loadRetry: 'Try again',
        notSavedRetry: 'Not saved. Click to try again',
        unsaved: 'Unsaved changes',
        unsavedRetry: 'Unsaved changes. Click to save now',
        saving: 'Saving…',
        saved: 'Saved to project',
    },
    share: {
        accessAnyone: 'Anyone with the link',
        accessSignedIn: 'Signed-in users',
        accessOff: 'Off',
        copyFailed: 'Copy failed. Select the link and copy it manually.',
        title: 'Share',
        description:
            'Read-only links show the latest published version. Publish to update what viewers see.',
        urlLabel: 'Share URL',
        copied: 'Copied',
        copy: 'Copy link',
        urlHidden:
            "This link's URL cannot be shown again. Regenerate it to get a new one.",
        access: 'Access',
        accessAria: 'Who can open this link',
        expires: 'Expires',
        live: 'Live updates',
        confirmRegenerate: 'Yes, regenerate',
        keepLink: 'Keep',
        regenerateWarning:
            'The current URL stops working for everyone who has it.',
        regenerate: 'Regenerate',
        create: 'Create link',
    },
    shareList: {
        loading: 'Loading…',
        empty: 'This diagram has no share links.',
        label: 'Share links',
        live: 'Live',
        made: 'Made',
        madeBy: 'Made by',
        madeByDeleted: 'Made by a deleted user',
        confirmRevoke: 'Yes, revoke',
        keep: 'Keep',
        revoke: 'Revoke',
        revokeWarning:
            'Anyone using this link loses access at once, including people watching it live. This cannot be undone.',
    },
    viewerPage: {
        brand: 'QBase',
        pageTitle: 'QBase - Shared diagram',
        titleNamed: 'QBase - {{name}}',
        loading: 'Loading…',
        notPublishedTitle: 'Not published yet',
        notPublishedDetail:
            'The link works, but its owner has not published this diagram yet. Try again later.',
        notFoundTitle: 'Link not available',
        notFoundDetail:
            'This link does not exist, has expired, or was revoked.',
        loginTitle: 'Sign in to view',
        loginDetail: 'The owner restricted this diagram to signed-in users.',
        signIn: 'Sign in',
        error: 'Could not load this diagram.',
        retry: 'Retry',
        status: 'v{{version}} · read-only',
        statusLive: 'v{{version}} · live · read-only',
        search: 'Search tables and fields',
    },
    viewerNode: {
        view: 'view',
        fieldCount_one: '{{count}} field',
        fieldCount_other: '{{count}} fields',
        unique: 'Unique',
        uniqueShort: 'UQ',
        notNull: 'Not null',
        noFields: 'No fields',
    },
};
