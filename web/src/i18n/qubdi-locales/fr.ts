// French text for the Qubdi (server) screens.
export const fr = {
    account: {
        errors: {
            invalid_credentials: 'E-mail ou mot de passe incorrect.',
            email_taken: 'Cet e-mail est déjà enregistré.',
            signup_disabled:
                'Les comptes sont créés par un administrateur. Demandez-lui un accès.',
            step_up_required:
                'Saisissez votre propre mot de passe pour continuer : cette action modifie un autre administrateur.',
            invalid_setup_token:
                'Ce jeton de configuration est incorrect. Utilisez le SETUP_TOKEN défini sur le serveur.',
            setup_token_required:
                'Le serveur n’a pas de SETUP_TOKEN : définissez-en un (16 caractères minimum) et redémarrez avant de créer le premier compte.',
            invalid_request: 'Veuillez vérifier les valeurs saisies.',
            wrong_password: 'Le mot de passe actuel est incorrect.',
            invalid_code:
                'Ce code est incorrect. Vérifiez l’application et réessayez.',
            managed_by_qauth:
                'Les comptes et les mots de passe sont gérés dans QAuth. Adressez-vous à votre administrateur QAuth.',
            qauth_forbidden:
                "Vous n'êtes pas administrateur de cette application dans QAuth : vous ne pouvez pas y créer de personnes. Contactez votre administrateur QAuth.",
            auth_unavailable:
                'La connexion est indisponible pour le moment : QAuth est injoignable. Réessayez dans un instant.',
            account_exists:
                'Un compte avec cette adresse existe déjà ici. Demandez à un administrateur de le lier.',
            invalid_challenge:
                'Cette connexion a pris trop de temps ou comportait trop de codes erronés. Saisissez à nouveau votre mot de passe.',
            mfa_code_required:
                'Saisissez le code de votre application d’authentification (ou un code de récupération).',
            mfa_unavailable:
                'La connexion en deux étapes est indisponible sur ce serveur pour le moment (sa clé de chiffrement est absente).',
            already_enabled: 'La connexion en deux étapes est déjà activée.',
            not_enabled: 'La connexion en deux étapes n’est pas activée.',
            setup_first: 'Commencez d’abord la configuration.',
            cannot_reset_self:
                'Désactivez votre propre connexion en deux étapes depuis le menu du compte.',
            weak_password:
                'Ce mot de passe ne respecte pas les règles ci-dessous.',
            same_password: 'Choisissez un mot de passe différent de l’actuel.',
            password_change_required:
                'Choisissez votre propre mot de passe avant de continuer.',
            forbidden: 'Vous n’avez pas la permission de faire cela.',
            not_found: 'Introuvable.',
            encryption_not_configured:
                'Ce serveur ne peut pas stocker de mots de passe (CONNECTION_KEY n’est pas définie).',
            name_taken: 'Ce nom est déjà utilisé.',
            password_required:
                'Saisissez à nouveau le mot de passe pour modifier l’hôte, le port ou le type d’une connexion enregistrée.',
            too_many_attempts:
                'Trop de tentatives échouées. Attendez quelques minutes et réessayez.',
            invalid_webhook: 'Cette URL de webhook n’est pas valide.',
            connection_required:
                'Choisissez d’abord une connexion enregistrée.',
            connection_not_found: 'Cette connexion enregistrée n’existe pas.',
            not_configured: 'Enregistrez d’abord les paramètres d’écart.',
            already_running: 'Une vérification est déjà en cours.',
            no_project:
                'Ouvrez ce diagramme depuis un projet avant de l’enregistrer sur le serveur.',
            last_admin:
                'Il doit rester au moins un administrateur pouvant se connecter.',
            cannot_disable_self:
                'Vous ne pouvez pas désactiver votre propre compte.',
            cannot_sign_out_self:
                'Vous ne pouvez pas vous déconnecter ici. Utilisez Se déconnecter dans le menu du compte.',
            invalid_name:
                'Utilisez des lettres ou des chiffres dans le nom du projet : il devient son adresse web.',
            reserved_name:
                'Ce nom est utilisé par l’application elle-même. Choisissez-en un autre.',
            cannot_delete_self:
                'Vous ne pouvez pas supprimer votre propre compte.',
            invalid_response:
                'Le serveur a envoyé une réponse que cette application ne peut pas lire.',
            requestFailed: 'Échec de la requête ({{code}}).',
            locked: 'Quelqu’un d’autre modifie ce diagramme.',
            lockedBy: '{{holder}} modifie ce diagramme.',
            poke_cooldown:
                'Vous avez fait une demande à l’instant. Patientez quelques minutes avant de recommencer.',
            poke_pending:
                'Quelqu’un a déjà demandé à l’éditeur de quitter le diagramme. Attendez la réponse, puis réessayez.',
            poke_expired: 'Le délai de cette demande est dépassé.',
            poke_answered: 'Cette demande a déjà reçu une réponse.',
            lock_changed: 'Ce diagramme n’est plus modifié depuis cette page.',
            lock_busy:
                'Ce diagramme change de main en ce moment. Réessayez dans un instant.',
            target_blocked:
                'Cette adresse de base de données n’est pas autorisée. Demandez à un administrateur d’autoriser son hôte.',
            privileged_login:
                'Ce compte SQL Server est sysadmin ou db_owner. Utilisez un compte qui ne peut que lire le schéma.',
            connection_failed:
                'Impossible de se connecter à la base de données. Vérifiez l’adresse, le port, le nom et les identifiants.',
            unreachable: 'Impossible de joindre le serveur.',
            invalidDiagram:
                'La copie serveur de ce diagramme n’a pas pu être lue.',
        },
        authDialog: {
            twoFactorTitle: 'Authentification en deux étapes',
            recoveryDescription:
                'Saisissez un de vos codes de récupération. Chacun ne fonctionne qu’une seule fois.',
            codeDescription:
                'Saisissez le code à 6 chiffres affiché par votre application d’authentification pour QBase.',
            verify: 'Vérifier',
            useAuthenticator:
                'Utiliser plutôt l’application d’authentification',
            useRecovery: 'Utiliser plutôt un code de récupération',
            back: 'Retour',
            signIn: 'Se connecter',
            createAdmin: 'Créer le compte administrateur',
            signInDescription:
                'Connectez-vous pour synchroniser vos diagrammes avec votre serveur QBase. Les comptes sont créés par un administrateur.',
            setupDescription:
                'Ce serveur n’a pas encore d’utilisateurs. Le premier compte devient son administrateur et peut créer tous les autres.',
            email: 'E-mail',
            password: 'Mot de passe',
            setupToken: 'Jeton de configuration',
            setupTokenHint:
                'C’est le SETUP_TOKEN défini par l’administrateur du serveur.',
        },
        accountMenu: {
            signIn: 'Se connecter',
            admin: 'Admin',
            adminSuffix: ' (admin)',
            thisProject: 'ce projet',
            projects: 'Projets',
            databaseConnections: 'Connexions aux bases de données',
            resync: 'Resynchroniser depuis la base',
            share: 'Partager',
            members: 'Membres',
            adminPanel: 'Panneau d’administration',
            changePassword: 'Changer le mot de passe',
            twoFactor: 'Authentification en deux étapes',
            signOut: 'Se déconnecter',
            signOutFailed:
                'Déconnexion impossible. Vérifiez votre connexion et réessayez.',
            signOutUnsavedTitle:
                'Se déconnecter avec des modifications non enregistrées ?',
            signOutUnsaved:
                'Certaines modifications n’ont pas pu être enregistrées sur le serveur. Se déconnecter supprime la copie conservée dans ce navigateur : elles seront perdues. Se déconnecter quand même ?',
            signOutAnyway: 'Se déconnecter quand même',
            signOutStay: 'Rester connecté',
        },
        changePassword: {
            forcedTitle: 'Choisissez votre propre mot de passe',
            title: 'Changer le mot de passe',
            forcedDescription:
                'Un administrateur a défini un mot de passe temporaire pour votre compte. Saisissez-le comme mot de passe actuel, puis choisissez-en un que vous seul connaissez.',
            description:
                'Saisissez votre mot de passe actuel et choisissez-en un nouveau.',
            currentPassword: 'Mot de passe actuel',
            newPassword: 'Nouveau mot de passe',
            factor: 'Code d’authentification ou de récupération',
            done: 'Mot de passe modifié. Les autres appareils ont été déconnectés.',
            refreshFailed:
                'Votre mot de passe a été modifié, mais cette page n’a pas pu se mettre à jour. Rechargez la page pour continuer.',
            submit: 'Changer le mot de passe',
            signOut: 'Se déconnecter',
        },
        codeField: {
            recoveryLabel: 'Code de récupération',
            authenticatorLabel: 'Code d’authentification',
            recoveryPlaceholder: 'Code de récupération',
            digitsPlaceholder: 'Code à 6 chiffres',
        },
        passwordField: {
            show: 'Afficher le mot de passe',
            placeholder: 'Mot de passe',
            rules: 'Règles du mot de passe',
            met: ' (respectée)',
            notMet: ' (non respectée)',
            rule: {
                min_length: 'Au moins {{length}} caractères',
                uppercase: 'Une majuscule',
                number: 'Un chiffre',
                symbol: 'Un symbole, comme ! ou #',
                email: 'Différent de votre adresse e-mail',
            },
        },
        signInPrompt: {
            needsSetup:
                'Ce serveur n’a pas encore d’utilisateurs. Créez le compte administrateur pour commencer.',
            signInSee:
                'Connectez-vous pour voir vos projets. Les comptes sont créés par un administrateur.',
            signInOpen:
                'Connectez-vous pour ouvrir vos projets. Les comptes sont créés par un administrateur.',
            createAdmin: 'Créer le compte administrateur',
            signIn: 'Se connecter',
        },
        sessionEnded:
            'Vous avez été déconnecté. Un compte ne peut être connecté qu’à un seul endroit à la fois : il l’a peut-être été sur un autre appareil ou navigateur.',
        poweredBy: 'Propulsé par',
        appShell: {
            needsServer:
                'Les projets nécessitent un serveur QBase. Définissez VITE_QUBDI_BACKEND_URL et connectez-vous pour les utiliser.',
        },
        listPager: {
            defaultNoun: 'éléments',
            none: 'Aucun {{noun}}',
            range: '{{from}}–{{to}} sur {{total}} {{noun}}',
            previous: 'Page précédente',
            next: 'Page suivante',
        },
        searchInput: {
            clear: 'Effacer la recherche',
        },
        userPicker: {
            change: 'Choisir un autre utilisateur',
            placeholder: 'Rechercher des utilisateurs par e-mail…',
            label: 'Rechercher des utilisateurs à affecter',
            matching: 'Utilisateurs correspondants',
            loading: 'Chargement…',
            noMatch:
                'Aucun utilisateur correspondant qui ne soit déjà affecté.',
            everyone: 'Tout le monde est déjà affecté.',
            narrow: ' Saisissez plus de caractères pour affiner la recherche.',
        },
        members: {
            title: 'Membres',
            fromProject:
                'L’accès à ce diagramme vient de son projet. Demandez à un administrateur de modifier qui peut l’ouvrir ou le modifier.',
            description:
                'Les propriétaires et les éditeurs peuvent modifier. Les lecteurs peuvent seulement lire.',
            syncFirst:
                'Synchronisez d’abord ce diagramme avec le serveur pour voir qui y a accès.',
        },
        twoFactor: {
            title: 'Authentification en deux étapes',
            codesTitle: 'Enregistrez vos codes de récupération',
            codesDescription:
                'Chaque code ne fonctionne qu’une fois, si vous perdez votre téléphone. Ils ne sont affichés que maintenant.',
            description:
                'Demande un code d’une application sur votre téléphone, en plus du mot de passe, lors de la connexion.',
            loading: 'Chargement…',
            unavailable:
                'La connexion en deux étapes n’est pas disponible sur ce serveur. La personne qui l’administre peut l’activer en définissant une clé de chiffrement (SECRETS_KEY).',
            authenticatorApps:
                'Google Authenticator, Microsoft Authenticator, Authy, 1Password ou toute autre application d’authentification',
            offText:
                'Elle est <strong>désactivée</strong>. Activez-la et un mot de passe volé ne suffira plus à accéder à votre compte.',
            setUp: 'Configurer',
            stepInstall: 'Installez {{apps}} sur votre téléphone.',
            stepScan:
                'Scannez ce code avec l’application, ou choisissez « saisir une clé » et tapez la clé ci-dessous.',
            qrAlt: 'QR code pour votre application d’authentification',
            stepType:
                'Saisissez le code à 6 chiffres que l’application affiche maintenant.',
            stepPassword:
                'Saisissez votre mot de passe pour confirmer que c’est bien vous.',
            turnOn: 'Activer',
            cancel: 'Annuler',
            recoveryCodes: 'Codes de récupération',
            copied: 'Copié',
            copy: 'Copier',
            download: 'Télécharger',
            savedLabel: 'J’ai enregistré ces codes',
            savedText: 'J’ai enregistré ces codes en lieu sûr',
            done: 'Terminé',
            onText: 'Elle est <strong>activée</strong>{{since}}. {{left}}',
            since: ' depuis le {{time}}',
            codesLeft_one:
                'Il vous reste {{count}} code de récupération inutilisé.',
            codesLeft_other:
                'Il vous reste {{count}} codes de récupération inutilisés.',
            renewCodes: 'Générer de nouveaux codes de récupération',
            turnOff: 'Désactiver',
            renewHelp:
                'Les anciens codes de récupération cessent de fonctionner. Confirmez avec votre mot de passe et un code de l’application.',
            disableHelp:
                'Confirmez avec votre mot de passe et un code de l’application (ou un code de récupération).',
            password: 'Mot de passe',
            factor: 'Code d’authentification ou de récupération',
            turnOffTwoFactor: 'Désactiver la double authentification',
            copyFailed:
                'Échec de la copie. Sélectionnez les codes et copiez-les à la main.',
            fileHeader: 'Codes de récupération QBase',
            fileNote:
                'Chaque code ne fonctionne qu’une fois. Gardez-les en lieu sûr.',
        },
        home: {
            roleOwner: 'Admin',
            roleEditor: 'Éditeur',
            roleViewer: 'Lecteur',
            title: 'Projets',
            description:
                'Chaque projet est son propre espace de travail. Ouvrez-en un pour travailler sur ses diagrammes de base de données.',
            searchPlaceholder: 'Rechercher des projets…',
            searchLabel: 'Rechercher des projets',
            noMatch: 'Aucun projet ne correspond à « {{query}} ».',
            empty: 'Aucun projet pour l’instant',
            adminCreate:
                'Créez le premier projet dans le <anchor>panneau d’administration</anchor>.',
            notAssigned:
                'Vous n’êtes affecté à aucun projet pour l’instant. Demandez à un administrateur de vous en ajouter un.',
            list: 'Projets',
            diagrams_one: '{{count}} diagramme',
            diagrams_other: '{{count}} diagrammes',
            noun: 'projets',
            pageTitle: 'QBase - Projets',
        },
    },
    adminProjects: {
        projects: {
            newProject: 'Nouveau projet',
            searchPlaceholder: 'Rechercher des projets…',
            searchLabel: 'Rechercher des projets',
            sortLabel: 'Trier les projets',
            sortHeading: 'Trier par',
            sortNameAsc: 'Nom (A à Z)',
            sortNameDesc: 'Nom (Z à A)',
            sortNewest: 'Plus récents d’abord',
            sortOldest: 'Plus anciens d’abord',
            listLabel: 'Projets',
            loading: 'Chargement…',
            noMatch: 'Aucun projet ne correspond à « {{query}} ».',
            none: 'Aucun projet pour l’instant.',
            members_one: '{{count}} membre',
            members_other: '{{count}} membres',
            diagrams_one: '{{count}} diagramme',
            diagrams_other: '{{count}} diagrammes',
            pagerNoun: 'projets',
            projectLabel: 'Projet {{name}}',
            noDescription: 'Aucune description',
            openWorkspace: 'Ouvrir l’espace de travail',
            tabMembers: 'Membres',
            tabSettings: 'Paramètres',
            emptyTitle: 'Aucun projet pour l’instant',
            emptyBody:
                'Un projet contient des diagrammes et décide qui peut les voir. Créez le premier, puis choisissez ses membres.',
            selectPrompt:
                'Sélectionnez un projet pour gérer qui peut y accéder.',
            roleViewer: 'lecteur',
            roleEditor: 'éditeur',
            createdTitle: 'Projet créé',
            createdBody:
                '{{name}} est prêt. Ajoutez les personnes qui peuvent l’utiliser.',
            addedTitle: '{{email}} ajouté',
            addedBody: 'En tant que {{role}} dans {{project}}.',
            roleChangedTitle: '{{email}} est maintenant {{role}}',
            removedTitle: '{{email}} retiré',
            removedBody: 'Cette personne n’a plus accès à {{project}}.',
            undoAlt: 'Annuler : redonner l’accès à {{email}}',
            undo: 'Annuler',
            savedTitle: 'Modifications enregistrées',
            deletedTitle: 'Projet supprimé',
        },
        members: {
            roleViewer: 'Lecteur',
            roleEditor: 'Éditeur',
            helpEditor: 'Peut créer et modifier des diagrammes dans ce projet',
            helpViewer: 'Peut seulement lire les diagrammes publiés',
            intro: 'Les administrateurs ont toujours un accès complet. Les autres ne voient que les projets auxquels ils sont affectés.',
            addPerson: 'Ajouter une personne',
            permissionNew: 'Permission du nouveau membre',
            assign: 'Affecter',
            assignedUsers: 'Utilisateurs affectés',
            nobody: 'Personne n’est affecté pour l’instant. Recherchez une personne ci-dessus pour lui donner accès.',
            permissionFor: 'Permission de {{email}}',
            removeLabel: 'Retirer {{email}}',
            remove: 'Retirer',
        },
        settings: {
            detailsLabel: 'Détails du projet',
            projectName: 'Nom du projet',
            description: 'Description',
            descriptionPlaceholder:
                'À quoi servent les diagrammes de ce projet',
            webAddress:
                'Adresse web : <code>{{path}}</code>. Renommer le projet la modifie.',
            saveChanges: 'Enregistrer les modifications',
            discard: 'Abandonner',
            deleteLabel: 'Supprimer le projet',
            deleteHeading: 'Supprimer ce projet',
            removes:
                'Supprime définitivement le projet, tous ses diagrammes avec leur historique et leurs liens de partage, et les personnes qui y étaient affectées.',
            deleteButton: 'Supprimer le projet',
            confirmTitle: 'Supprimer le projet ?',
            confirmBody:
                '<strong>{{name}}</strong>, tous ses diagrammes et les affectations de ses membres seront supprimés. Cette action est irréversible.',
            confirmPrompt:
                'Pour confirmer, saisissez le nom du projet : <strong>{{name}}</strong>',
            confirmItsYou:
                'La suppression d’un projet supprime tout ce qu’il contient. Saisissez votre propre mot de passe pour confirmer que c’est bien vous.',
            confirmItsYouCode:
                'La suppression d’un projet supprime tout ce qu’il contient. Saisissez votre propre mot de passe et un code de votre application d’authentification (ou un code de récupération) pour confirmer que c’est bien vous.',
            cancel: 'Annuler',
        },
        newProject: {
            title: 'Nouveau projet',
            description:
                'Un projet contient des diagrammes et décide qui peut les voir. Vous choisissez les personnes juste après.',
            formLabel: 'Créer un projet',
            name: 'Nom du projet',
            optionalDescription: 'Description (facultative)',
            cancel: 'Annuler',
            create: 'Créer le projet',
        },
        links: {
            revokedTitle: 'Lien révoqué',
            revokedBody:
                'Son adresse n’ouvre plus le diagramme, pour personne.',
            title: 'Liens de partage',
            description:
                '{{title}}. L’adresse d’un lien n’est affichée qu’une fois, à la personne qui l’a créé : elle ne peut donc pas être listée ici, mais le lien peut être désactivé.',
            close: 'Fermer',
        },
        diagrams: {
            searchPlaceholder: 'Rechercher des diagrammes par titre…',
            searchLabel: 'Rechercher des diagrammes',
            colDiagram: 'Diagramme',
            colProject: 'Projet',
            colOwner: 'Propriétaire',
            colUpdated: 'Modifié',
            colPublished: 'Publié',
            colEditing: 'En édition',
            colShareLinks: 'Liens de partage',
            loading: 'Chargement…',
            noMatch: 'Aucun titre de diagramme ne correspond à « {{query}} ».',
            noMatchInProject:
                'Aucun titre de diagramme ne correspond à « {{query}} » dans {{project}}.',
            projectEmpty: '{{project}} ne contient aucun diagramme.',
            none: 'Il n’y a pas encore de diagrammes.',
            openInEditor: 'Ouvrir dans l’éditeur',
            unknown: 'Inconnu',
            deletedUser: 'Utilisateur supprimé',
            never: 'Jamais',
            someone: 'Quelqu’un',
            noOne: 'Personne',
            linksNone: 'Aucun',
            linksLabel: 'Liens de partage de {{title}} : {{count}} actif(s)',
            linksActive: '{{count}} actif(s)',
            pagerNoun: 'diagrammes',
        },
        overview: {
            updated: 'Mis à jour {{time}}',
            refresh: 'Actualiser',
            figuresError: 'Les chiffres n’ont pas pu être chargés : {{error}}',
            loadingFigures: 'Chargement des chiffres',
            tileUsers: 'Utilisateurs',
            tileProjects: 'Projets',
            tileDiagrams: 'Diagrammes',
            tileLinks: 'Liens de partage ouverts',
            tileEditing: 'En cours d’édition',
            tileDrift: 'Vérifications d’écart, 24 dernières heures',
            usersActive: '{{value}} actifs',
            admins_one: '{{formatted}} admin',
            admins_other: '{{formatted}} admins',
            usersSignedIn: '{{value}} connectés maintenant',
            diagramsPublished: '{{value}} publiés',
            latestTitle: 'Activité récente',
            seeAll: 'Voir toute l’activité',
            latestError:
                'L’activité récente n’a pas pu être chargée : {{error}}',
            loading: 'Chargement…',
            nothing: 'Rien ne s’est encore passé.',
            dayAndTime: '{{day}}, {{time}}',
        },
        chart: {
            title: 'Activité, 7 derniers jours',
            subtitle:
                'Événements par jour. Les enregistrements ne sont pas comptés.',
            view: 'Affichage',
            chart: 'Graphique',
            table: 'Tableau',
            events_one: '{{formatted}} événement',
            events_other: '{{formatted}} événements',
            dayEvents: '{{day}} : {{events}}',
            today: 'Aujourd’hui',
            todayTag: 'aujourd’hui',
            caption: 'Événements par jour',
            colDay: 'Jour',
            colEvents: 'Événements',
            summaryNone: 'Rien ne s’est passé ces 7 derniers jours.',
            summary: '{{events}} en 7 jours.',
            summaryBusiest:
                '{{events}} en 7 jours, avec un pic le {{day}} ({{busiest}}).',
        },
        activity: {
            what: 'Quoi',
            kindLabel: 'Type d’activité',
            who: 'Qui',
            chooseWho: 'Choisir qui a agi',
            anyone: 'Tout le monde',
            everyone: 'Afficher l’activité de tout le monde',
            from: 'Du',
            to: 'Au',
            showSaves: 'Afficher chaque enregistrement',
            diagramChip: 'Diagramme : {{label}}',
            showEveryDiagram: 'Afficher tous les diagrammes',
            clearFilters: 'Effacer les filtres',
            exporting: 'Exportation…',
            exportCsv: 'Exporter en CSV',
            refresh: 'Actualiser',
            loading: 'Chargement…',
            noMatch: 'Rien ne correspond à ces filtres.',
            empty: 'Rien ne s’est encore passé.',
            savesHidden:
                ' Les enregistrements sont masqués : cochez « Afficher chaque enregistrement » pour les inclure.',
            shown: '{{count}} affiché(s)',
            shownAll: '{{count}} affiché(s), c’est tout',
            loadMore: 'Charger plus',
            exportedTitle: 'Activité exportée',
            exportedTruncated:
                'Les {{rows}} lignes les plus récentes. D’autres correspondaient : réduisez les dates pour obtenir le reste.',
            exportedRows_one: '{{count}} ligne enregistrée en CSV.',
            exportedRows_other: '{{count}} lignes enregistrées en CSV.',
            groupAll: 'Toute l’activité',
            groupUsers: 'Utilisateurs',
            groupProjects: 'Projets et accès',
            groupDiagrams: 'Diagrammes',
            groupSharing: 'Liens de partage',
            groupChecks: 'Écart de base de données et lint',
            groupExports: 'Exportations',
            today: 'Aujourd’hui',
            yesterday: 'Hier',
            showOnlyPerson: 'Afficher seulement ce qu’a fait {{name}}',
            showOnlyDiagram: 'Afficher seulement l’activité sur {{name}}',
        },
        ago: {
            justNow: 'à l’instant',
            rightNow: 'maintenant',
            past: 'il y a {{unit}}',
            future: 'dans {{unit}}',
            second_one: '{{count}} seconde',
            second_other: '{{count}} secondes',
            minute_one: '{{count}} minute',
            minute_other: '{{count}} minutes',
            hour_one: '{{count}} heure',
            hour_other: '{{count}} heures',
            day_one: '{{count}} jour',
            day_other: '{{count}} jours',
            week_one: '{{count}} semaine',
            week_other: '{{count}} semaines',
            month_one: '{{count}} mois',
            month_other: '{{count}} mois',
            year_one: '{{count}} an',
            year_other: '{{count}} ans',
        },
        sentence: {
            deletedUser: 'Un utilisateur supprimé',
            deletedDiagram: 'un diagramme supprimé',
            deletedProject: 'un projet supprimé',
            deletedTarget: 'un utilisateur supprimé',
            deletedConnection: 'une connexion',
            inProject: ' dans ',
            accessAnyone: 'toute personne ayant le lien',
            accessSignedIn: 'utilisateurs connectés uniquement',
            accessOff: 'désactivé',
            madeAgo: 'créé {{ago}}',
            details: ' ({{details}})',
            listSeparator: ', ',
            listAnd: '{{list}} et {{last}}',
            changedPassword: 'mot de passe',
            changedAdmin: 'accès administrateur',
            changedStatus: 'statut',
            userRegister: ' s’est inscrit comme premier administrateur',
            userCreate: ' a créé le compte de ',
            userUpdateChanged: ' a modifié le {{what}} de ',
            userUpdate: ' a mis à jour le compte de ',
            userDelete: ' a supprimé le compte de ',
            userDisable: ' a désactivé le compte de ',
            userEnable: ' a activé le compte de ',
            userSignOutBefore: ' a déconnecté ',
            userSignOutAfter: ' partout',
            userSignIn: ' s’est connecté',
            userLogout: ' s’est déconnecté',
            userSignInFailed:
                ' a échoué à se connecter ou à vérifier son mot de passe',
            userPasswordCheckFailed: ' a saisi un mauvais mot de passe actuel',
            userLocked: ' a été bloqué après trop de tentatives échouées',
            userPasswordChange: ' a changé son mot de passe',
            mfaSetup: ' a commencé à configurer la connexion en deux étapes',
            mfaEnable: ' a activé la connexion en deux étapes',
            mfaDisable: ' a désactivé la connexion en deux étapes',
            mfaResetCli:
                ' a vu sa connexion en deux étapes réinitialisée en ligne de commande',
            mfaReset: ' a réinitialisé la connexion en deux étapes de ',
            mfaRecoveryUsed: ' a utilisé un code de récupération',
            mfaRecoveryRenew: ' a généré de nouveaux codes de récupération',
            mfaFailed: ' a saisi un mauvais code de connexion en deux étapes',
            projectCreate: ' a créé le projet ',
            projectUpdate: ' a modifié le projet ',
            projectDelete: ' a supprimé le projet ',
            projectMemberGave: ' a donné à ',
            projectMemberAccess: ' l’accès {{role}} à ',
            projectMemberChanged: ' a modifié l’accès de ',
            projectMemberTo: ' en ',
            projectMemberRemoveBefore: ' a retiré ',
            projectMemberRemoveAfter: ' de ',
            diagramCreate: ' a créé le diagramme ',
            diagramUpdate: ' a enregistré ',
            diagramDelete: ' a supprimé le diagramme ',
            diagramPublish: ' a publié ',
            diagramVersion: ' v{{version}}',
            shareCreate: ' a créé un lien de partage pour ',
            shareCreateAccess: ' ({{access}})',
            shareUpdate: ' a modifié un lien de partage de ',
            shareUpdateAccess: ' en {{access}}',
            shareRevoke: ' a révoqué un lien de partage de ',
            shareRegenerate:
                ' a généré une nouvelle adresse pour un lien de partage de ',
            connectionCreate: ' a enregistré la connexion ',
            connectionUpdate: ' a modifié la connexion ',
            connectionDelete: ' a supprimé la connexion ',
            commentCreate: ' a ajouté un commentaire sur ',
            commentUpdate: ' a modifié un commentaire sur ',
            commentResolve: ' a résolu un commentaire sur ',
            commentDelete: ' a supprimé un commentaire sur ',
            driftConfigure:
                ' a modifié les paramètres d’écart de base de données de ',
            driftCheck: ' a vérifié l’écart de base de données de ',
            driftDismiss: ' a ignoré l’écart de base de données de ',
            lintConfigure: ' a modifié les paramètres de lint de ',
            introspectHost: ' a lu la base de données sur {{host}}',
            introspect: ' a lu une base de données',
            auditExport: ' a exporté le journal d’activité',
            auditExportRows_one:
                ' a exporté le journal d’activité ({{count}} ligne)',
            auditExportRows_other:
                ' a exporté le journal d’activité ({{count}} lignes)',
            unknownAction: ' a effectué {{action}}',
        },
    },
    adminUsers: {
        shell: {
            title: 'QBase - Administration',
            titleWithSection: 'QBase - Administration - {{section}}',
            backToEditor: 'Retour à l’éditeur',
            topNavLabel: 'Administration',
            notFound: 'Désolé, nous ne trouvons pas cette page.',
        },
        nav: {
            ariaLabel: 'Sections d’administration',
        },
        sections: {
            overview: {
                label: 'Vue d’ensemble',
                description:
                    'Totaux des utilisateurs, projets, diagrammes et liens de partage, et activité récente.',
            },
            projects: {
                label: 'Projets',
                description:
                    'Organisez les diagrammes en projets et choisissez qui peut accéder à chacun.',
            },
            users: {
                label: 'Utilisateurs',
                description:
                    'Créez des utilisateurs, choisissez les administrateurs et activez ou désactivez des comptes.',
            },
            diagrams: {
                label: 'Diagrammes',
                description:
                    'Chaque diagramme avec son projet, son propriétaire et ses liens de partage, pour pouvoir révoquer un lien.',
            },
            activity: {
                label: 'Activité',
                description:
                    'Qui a fait quoi et quand, du plus récent au plus ancien : publications, liens de partage et modifications des utilisateurs et des projets.',
            },
        },
        projectFilter: {
            searchPlaceholder: 'Rechercher des projets…',
            searchLabel: 'Rechercher des projets',
            matchingProjects: 'Projets correspondants',
            loading: 'Chargement…',
            noMatch: 'Aucun projet ne correspond.',
            noProjects: 'Il n’y a aucun projet.',
            narrow: 'Saisissez plus de caractères pour affiner la recherche.',
            choose: 'Choisir un projet',
            all: 'Tous les projets',
            showEvery: 'Afficher tous les projets',
        },
        newUser: {
            title: 'Nouvel utilisateur',
            description:
                'Les personnes ne peuvent pas s’inscrire elles-mêmes. Créez leur compte ici, puis affectez-les à des projets.',
            formLabel: 'Créer un utilisateur',
            email: 'E-mail',
            temporaryPassword: 'Mot de passe temporaire',
            confirmCreate:
                "QAuth crée le compte et demande donc votre propre mot de passe pour confirmer que c'est bien vous.",
            confirmCreateCode:
                "QAuth crée le compte et demande donc votre propre mot de passe et un code de votre application d'authentification (ou un code de récupération).",
            makeAdmin: 'Faire de cet utilisateur un administrateur',
            cancel: 'Annuler',
            create: 'Créer l’utilisateur',
        },
        sessions: {
            unknownBrowser: 'Navigateur inconnu',
            browserOn: '{{browser}} sur {{system}}',
            title: 'Sessions',
            description:
                '{{email}}. Un compte n’a qu’une session active : se connecter ailleurs met fin à la précédente.',
            loading: 'Chargement…',
            none: 'Connecté nulle part.',
            listLabel: 'Sessions actives',
            signedIn: 'Connecté',
            lastActive: ', dernière activité',
            close: 'Fermer',
            signOutEverywhere: 'Déconnecter partout',
            signedOutTitle: 'Déconnecté',
            alreadySignedOutTitle: 'Déjà déconnecté',
            signedOutDescription: '{{email}} a été déconnecté partout.',
            notSignedInDescription: '{{email}} n’était pas connecté.',
        },
        users: {
            bulkEnabled_one: '{{count}} utilisateur activé',
            bulkEnabled_other: '{{count}} utilisateurs activés',
            bulkDisabled_one: '{{count}} utilisateur désactivé',
            bulkDisabled_other: '{{count}} utilisateurs désactivés',
            bulkDeleted_one: '{{count}} utilisateur supprimé',
            bulkDeleted_other: '{{count}} utilisateurs supprimés',
            nothingToChange: 'Rien à modifier',
            nothingToChangeDescription:
                'Ils étaient déjà dans cet état, ou n’existent plus.',
            leftAsTheyWere_one: '{{count}} compte laissé tel quel.',
            leftAsTheyWere_other: '{{count}} comptes laissés tels quels.',
            createdTitle: 'Utilisateur créé',
            createdDescription:
                '{{email}} peut maintenant se connecter. Affectez-le ensuite à des projets.',
            searchPlaceholder: 'Rechercher des utilisateurs par e-mail…',
            searchLabel: 'Rechercher des utilisateurs',
            newUser: 'Nouvel utilisateur',
            filterByStatus: 'Filtrer par statut',
            filterAll: 'Tous',
            filterActive: 'Actifs',
            filterDisabled: 'Désactivés',
            selected: '{{count}} sélectionné(s)',
            bulkToolbar: 'Actions pour les utilisateurs sélectionnés',
            enableSelected: 'Activer les utilisateurs sélectionnés',
            disableSelected: 'Désactiver les utilisateurs sélectionnés',
            deleteSelected: 'Supprimer les utilisateurs sélectionnés',
            enable: 'Activer',
            disable: 'Désactiver',
            delete: 'Supprimer',
            clearSelection: 'Effacer la sélection',
            selectAll: 'Sélectionner tous les utilisateurs de cette page',
            colEmail: 'E-mail',
            colRole: 'Rôle',
            colStatus: 'Statut',
            colLastSignIn: 'Dernière connexion',
            colProjects: 'Projets',
            colActions: 'Actions',
            loading: 'Chargement…',
            noMatch: 'Aucun utilisateur ne correspond à « {{query}} ».',
            noActive: 'Aucun utilisateur actif.',
            noDisabled: 'Aucun utilisateur désactivé.',
            noUsers: 'Aucun utilisateur pour l’instant.',
            selectUser: 'Sélectionner {{email}}',
            cannotSelectSelf: 'Vous ne pouvez pas vous sélectionner',
            you: '(vous)',
            admin: 'Admin',
            member: 'Membre',
            active: 'Actif',
            disabled: 'Désactivé',
            twoFactorBadge: '2FA',
            twoFactorHint:
                'Se connecte avec une application d’authentification en plus du mot de passe',
            never: 'Jamais',
            signedInNow: 'Connecté',
            adminRemoved: 'Droits d’admin retirés',
            madeAdmin: 'Nommé admin',
            removeAdmin: 'Retirer les droits d’admin',
            makeAdmin: 'Nommer admin',
            makeAdminTitle: 'Faire de cette personne un administrateur ?',
            makeAdminDescription:
                '{{email}} pourra tout faire comme un administrateur : gérer les utilisateurs, les projets et tous les diagrammes.',
            confirmGrant:
                'Cela donne à quelqu’un tous les droits d’administrateur. Saisissez votre propre mot de passe pour confirmer que c’est bien vous.',
            confirmGrantCode:
                'Cela donne à quelqu’un tous les droits d’administrateur. Saisissez votre propre mot de passe et un code de votre application d’authentification (ou un code de récupération) pour confirmer que c’est bien vous.',
            userDisabled: 'Utilisateur désactivé',
            userEnabled: 'Utilisateur activé',
            resetPasswordOf: 'Réinitialiser le mot de passe de {{email}}',
            resetPassword: 'Réinitialiser le mot de passe',
            resetTwoFactorOf:
                'Réinitialiser la double authentification de {{email}}',
            resetTwoFactorHint:
                'Réinitialiser la double authentification (téléphone perdu)',
            sessionsOf: 'Sessions de {{email}}',
            sessions: 'Sessions',
            useSignOut: 'Utilisez Se déconnecter dans le menu du compte',
            deleteOf: 'Supprimer {{email}}',
            deleteUserHint: 'Supprimer l’utilisateur',
            deleteUserConfirm: 'Supprimer l’utilisateur',
            cannotDeleteSelf: 'Vous ne pouvez pas vous supprimer',
            pagerNoun: 'utilisateurs',
            resetDescription:
                'Définissez un nouveau mot de passe pour {{email}}. Cette personne sera déconnectée partout.',
            passwordChanged: 'Mot de passe modifié',
            signedOutEverywhere: '{{email}} a été déconnecté partout.',
            newPassword: 'Nouveau mot de passe',
            setPassword: 'Définir le mot de passe',
            deleteTitle: 'Supprimer l’utilisateur ?',
            deleteDescription:
                '{{email}} perdra l’accès immédiatement. Les diagrammes qu’il a créés restent dans leurs projets et deviennent les vôtres.',
            cancel: 'Annuler',
            userDeleted: 'Utilisateur supprimé',
            resetMfaTitle: 'Réinitialiser la connexion en deux étapes ?',
            resetMfaDescription:
                '{{email}} sera déconnecté partout et pourra ensuite se connecter avec le mot de passe seul. Utilisez ceci s’il a perdu son téléphone et ses codes de récupération. Il pourra la reconfigurer depuis le menu du compte.',
            resetMfaAction: 'Réinitialiser la double authentification',
            confirmItsYou:
                'Cette action modifie un autre administrateur. Saisissez votre propre mot de passe pour confirmer que c’est bien vous.',
            confirmItsYouCode:
                'Cette action modifie un autre administrateur. Saisissez votre propre mot de passe et un code de votre application d’authentification (ou un code de récupération) pour confirmer que c’est bien vous.',
            ownPassword: 'Votre mot de passe',
            ownCode: 'Votre code',
            mfaResetDone: 'Double authentification réinitialisée',
            bulkDeleteTitle_one: 'Supprimer {{count}} utilisateur ?',
            bulkDeleteTitle_other: 'Supprimer {{count}} utilisateurs ?',
            bulkDisableTitle_one: 'Désactiver {{count}} utilisateur ?',
            bulkDisableTitle_other: 'Désactiver {{count}} utilisateurs ?',
            bulkDeleteDescription:
                'Ils perdent l’accès immédiatement et les comptes ne peuvent pas être rétablis. Les diagrammes qu’ils ont créés restent dans leurs projets et deviennent les vôtres.',
            bulkDisableDescription:
                'Ils sont déconnectés immédiatement et ne peuvent plus se connecter tant que vous ne les réactivez pas. Leurs diagrammes et leurs accès aux projets restent inchangés.',
            bulkDeleteAction_one: 'Supprimer {{count}} utilisateur',
            bulkDeleteAction_other: 'Supprimer {{count}} utilisateurs',
            bulkDisableAction_one: 'Désactiver {{count}} utilisateur',
            bulkDisableAction_other: 'Désactiver {{count}} utilisateurs',
        },
    },
    database: {
        connections: {
            title: 'Connexions aux bases de données',
            titleNew: 'Nouvelle connexion',
            titleEdit: 'Modifier la connexion',
            descriptionList:
                'Enregistrées pour {{project}}. Ses éditeurs les utilisent pour importer, resynchroniser et vérifier l’écart. Les mots de passe sont stockés chiffrés et ne sont plus jamais affichés.',
            descriptionForm:
                'Se connecte en lecture seule pour lire le schéma.',
            noStore:
                'Ce serveur ne peut pas encore stocker de mots de passe, donc aucune connexion ne peut être enregistrée. La personne qui l’administre doit définir <code>CONNECTION_KEY</code> (au moins 32 caractères) et le redémarrer.',
            loading: 'Chargement…',
            empty: 'Aucune connexion pour l’instant.',
            listLabel: 'Connexions',
            editAria: 'Modifier {{name}}',
            deleteAria: 'Supprimer {{name}}',
            add: 'Ajouter une connexion',
            namePlaceholder: 'Nom, par ex. Réplique de production',
            nameLabel: 'Nom',
            dialectLabel: 'Type de base de données',
            host: 'Hôte',
            port: 'Port',
            database: 'Base de données',
            user: 'Utilisateur',
            password: 'Mot de passe',
            passwordMoves:
                'Mot de passe (requis pour changer l’hôte, le port ou le type)',
            passwordKeep:
                'Mot de passe (laissez vide pour conserver celui enregistré)',
            ssl: 'Utiliser SSL / TLS',
            sslOff: 'SSL / TLS est désactivé : le mot de passe et le schéma circulent non chiffrés. N’utilisez cette option que sur un réseau de confiance.',
            trustCertificate: 'Faire confiance au certificat du serveur',
            testNeedsPassword:
                'Saisissez le mot de passe pour tester la connexion',
            test: 'Tester la connexion',
            back: 'Retour',
            working: 'En cours…',
            save: 'Enregistrer',
            tested_one: 'Connecté à {{database}}. {{count}} schéma trouvé.',
            tested_other: 'Connecté à {{database}}. {{count}} schémas trouvés.',
            deleteTitle: 'Supprimer cette connexion ?',
            deleteBody:
                '« {{name}} » est supprimée pour tout le monde dans {{project}}. Tout ce qui l’utilise, comme une vérification d’écart, nécessite une autre connexion.',
            cancel: 'Annuler',
            delete: 'Supprimer',
        },
        importFromDb: {
            badMetadata:
                'Le serveur a renvoyé des métadonnées dans un format inattendu.',
            title: 'Importer depuis une base de données',
            descriptionConnect:
                'Connexion en lecture seule pour lire le schéma. Les identifiants ne sont utilisés que pour cette requête, sauf si vous enregistrez la connexion.',
            descriptionSelect:
                'Choisissez les schémas et les tables à importer.',
            descriptionPreview: 'Vérifiez ce qui sera créé.',
            savedConnection: 'Connexion enregistrée',
            newConnection: 'Nouvelle connexion',
            dialectLabel: 'Type de base de données',
            host: 'Hôte',
            port: 'Port',
            database: 'Base de données',
            user: 'Utilisateur',
            password: 'Mot de passe',
            passwordSaved:
                'Mot de passe (laissez vide pour utiliser celui enregistré)',
            ssl: 'Utiliser SSL / TLS',
            sslOff: 'SSL / TLS est désactivé : le mot de passe et le schéma circulent non chiffrés. N’utilisez cette option que sur un réseau de confiance.',
            trustCertificate: 'Faire confiance au certificat du serveur',
            saveAsPlaceholder: 'Enregistrer cette connexion sous… (facultatif)',
            saveAsLabel: 'Enregistrer la connexion sous',
            connect: 'Se connecter',
            connecting: 'Connexion…',
            noTables: 'Aucune table trouvée dans cette base de données.',
            showMore: 'Afficher plus ({{remaining}} restantes)',
            schemaAria: 'Schéma {{schema}}',
            viewSuffix: ' (vue)',
            back: 'Retour',
            next: 'Suivant',
            diagramName: 'Nom du diagramme',
            tables_one: '{{count}} table',
            tables_other: '{{count}} tables',
            views_one: ' et {{count}} vue',
            views_other: ' et {{count}} vues',
            schemas_one: '{{count}} schéma',
            schemas_other: '{{count}} schémas',
            summary:
                '{{tables}}{{views}} de {{schemas}} ({{list}}). Les relations entre les tables sélectionnées sont aussi importées.',
            create: 'Créer le diagramme',
            creating: 'Création…',
        },
        changes: {
            none: 'aucun',
            groupTables: 'Tables',
            groupColumns: 'Colonnes',
            groupIndexes: 'Index',
            groupRelationships: 'Relations',
            addTable: 'Ajouter la table {{key}}',
            addView: 'Ajouter la vue {{key}}',
            removeTable: 'Supprimer la table {{key}}',
            removeView: 'Supprimer la vue {{key}}',
            tableComment: 'Modifier la description de {{table}}',
            columnAdded: 'Ajouter la colonne {{table}}.{{column}} ({{type}})',
            columnRemoved: 'Supprimer la colonne {{table}}.{{column}}',
            columnChanged:
                'Modifier la colonne {{table}}.{{column}} : {{changes}}',
            indexAdded: "Ajouter l'index {{name}} sur {{table}} ({{columns}})",
            indexAddedUnique:
                "Ajouter l'index unique {{name}} sur {{table}} ({{columns}})",
            indexRemoved:
                "Supprimer l'index {{name}} sur {{table}} ({{columns}})",
            indexRemovedUnique:
                "Supprimer l'index unique {{name}} sur {{table}} ({{columns}})",
            relationshipAdded:
                'Ajouter la relation {{name}} : {{from}}({{fromColumns}}) → {{to}}({{toColumns}})',
            relationshipRemoved:
                'Supprimer la relation {{name}} : {{from}}({{fromColumns}}) → {{to}}({{toColumns}})',
            relationshipChanged:
                'Modifier la relation {{name}} : désormais {{from}}({{fromColumns}}) → {{to}}({{toColumns}})',
            renameHint: '{{from}} a peut-être été renommé en {{to}}',
            renameTable:
                'Renommer la table {{from}} → {{to}} (garde la position, la couleur et les relations)',
            renameColumn: 'Renommer la colonne {{table}}.{{from}} → {{to}}',
            fieldType: 'type {{from}} → {{to}}',
            nullable: 'désormais nullable',
            notNull: 'désormais NOT NULL',
            primaryKey: 'désormais clé primaire',
            notPrimaryKey: "n'est plus clé primaire",
            unique: 'désormais unique',
            notUnique: "n'est plus unique",
            autoIncrement: 'désormais auto-incrémenté',
            notAutoIncrement: "n'est plus auto-incrémenté",
            fieldDefault: 'valeur par défaut {{from}} → {{to}}',
            fieldLength: 'longueur {{from}} → {{to}}',
            fieldPrecision: 'précision {{from}} → {{to}}',
            fieldScale: 'échelle {{from}} → {{to}}',
            fieldComment: 'description modifiée',
        },
        resync: {
            title: 'Resynchroniser depuis la base',
            description:
                'Récupère les changements de la base de données en service. La disposition, les couleurs, les zones, les notes et les descriptions sont conservées.',
            noSource:
                'Ce diagramme n’a pas été importé depuis une base de données dans ce navigateur, donc il n’y a pas de source à resynchroniser. Utilisez Importer depuis une base de données pour en créer une.',
            lastSynced: 'Dernière synchronisation {{date}}.',
            passwordLabel: 'Mot de passe de la base de données',
            passwordRequired:
                'Saisissez le mot de passe de la base de données pour continuer.',
            checking: 'Vérification…',
            check: 'Rechercher les changements',
            clean: 'Aucun changement. Le diagramme correspond à la base de données.',
            possibleRenames: 'Renommages possibles',
            back: 'Retour',
            applying: 'Application…',
            apply: 'Appliquer {{n}} sélectionné(s)',
            applied: '{{n}} changement(s) appliqué(s)',
            serverNotUpdated:
                'Appliqué ici, mais la copie serveur n’est pas mise à jour',
        },
        drift: {
            badgeFailed: 'Échec de la vérification',
            badge: 'Écart : {{total}}',
            severity: {
                breaking: 'Bloquant',
                warning: 'Avertissement',
                info: 'Info',
            },
            control: 'Écart',
            title: 'Écart de base de données',
            description:
                'Compare ce diagramme à la base de données en service et indique où ils ne correspondent plus.',
            notOnServer:
                'Ce diagramme n’est pas encore sur le serveur. Il est envoyé automatiquement quand vous enregistrez les paramètres.',
            nothing: 'Rien.',
            savedConnection: 'Connexion enregistrée',
            chooseConnection: 'Choisir une connexion enregistrée',
            addConnection: 'Ajouter une connexion',
            manageConnections: 'Gérer les connexions',
            noConnections:
                'Il n’y a pas encore de connexion enregistrée dans ce projet. Ajoutez la base de données que ce diagramme décrit pour la comparer.',
            webhookLabel: 'URL du webhook',
            webhookPlaceholder:
                'URL du webhook (facultative) : reçoit un POST JSON quand un écart est détecté',
            webhookSaved:
                'Webhook enregistré pour {{host}} : saisissez une nouvelle URL pour le remplacer',
            removeWebhook: 'Retirer le webhook',
            webhookRemoved:
                'Le webhook enregistré sera retiré la prochaine fois que vous appuierez sur Vérifier maintenant',
            working: 'En cours…',
            checkNow: 'Vérifier maintenant',
            lastCheck: 'Dernière vérification {{date}} :',
            statusClean: 'aucun écart',
            statusError: 'échec de la vérification',
            statusDrifted: '{{n}} différence(s)',
            webhookSuffix: ' · webhook {{url}}',
            onlyInDatabase: 'Uniquement dans la base de données',
            onlyInDiagram: 'Uniquement dans le diagramme',
            differs: 'Les définitions diffèrent',
            hint: 'Astuce : {{hint}}',
            notImported:
                'Ce diagramme n’a pas été importé depuis une base de données dans ce navigateur',
            update: 'Mettre à jour le diagramme depuis la base',
            dismissed: 'Ignoré',
            dismiss: 'Ignorer',
            noCheckYet:
                'Aucune vérification n’a encore été lancée. Choisissez une connexion et appuyez sur Vérifier maintenant.',
            thisProject: 'ce projet',
        },
        getLatest: {
            failedTitle: 'Impossible d’obtenir la dernière version',
            title: 'Obtenir la dernière version ?',
            description:
                '« {{name}} » est remplacé par la version enregistrée dans le projet. Les modifications non enregistrées dans le projet sont perdues.',
            cancel: 'Annuler',
            confirm: 'Obtenir la dernière',
            aria: 'Obtenir la dernière version depuis le serveur',
        },
        lint: {
            button: 'Lint',
            panel: 'Lint',
            heading:
                'Lint du schéma ({{errors}} erreurs, {{warnings}} avertissements, {{info}} infos)',
            settings: 'Paramètres du lint',
            close: 'Fermer le lint',
            clean: 'Aucun problème trouvé.',
            severityTitle: {
                error: 'Erreurs',
                warning: 'Avertissements',
                info: 'Infos',
            },
            showOnCanvas: 'Afficher sur le canevas',
            fix: 'Corriger',
            fixStaleTitle: 'Cette correction ne s’applique plus',
            fixStaleBody: 'Le diagramme a changé depuis la vérification.',
            fixApplied: 'Correction appliquée',
            saveFailedTitle:
                'Les paramètres du lint n’ont pas été enregistrés sur le serveur',
            saveFailedBody:
                'Les paramètres précédents sont rétablis. Réessayez.',
        },
        lintText: {
            messages: {
                noPrimaryKey: 'La table {{table}} n’a pas de clé primaire.',
                orphanTable: 'La table {{table}} n’a aucune relation.',
                noDescription: 'La table {{table}} n’a pas de description.',
                reservedTable:
                    'Le nom de table « {{table}} » est un mot réservé.',
                reservedColumn:
                    'La colonne « {{table}}.{{column}} » est un mot réservé.',
                varcharNoLength:
                    'La colonne {{table}}.{{column}} est de type {{type}} sans longueur.',
                nullableInUniqueIndex:
                    'La colonne {{table}}.{{column}} est nullable mais fait partie de l’index unique {{index}}.',
                nullableUnique:
                    'La colonne {{table}}.{{column}} est nullable mais unique.',
                indexRepeatsPk:
                    'L’index {{index}} sur {{table}} répète la clé primaire.',
                indexDuplicate:
                    'L’index {{index}} sur {{table}} duplique {{other}}.',
                indexCovered:
                    'L’index {{index}} sur {{table}} est déjà couvert par {{other}}.',
                indexCoveredByPk:
                    'L’index {{index}} sur {{table}} est déjà couvert par la clé primaire.',
                fkTypeMismatch:
                    '{{from}}.{{column}} est de type {{type}} mais référence {{to}}.{{toColumn}} qui est de type {{toType}}.',
                fkNoIndex:
                    'La clé étrangère {{from}}({{columns}}) → {{to}} n’a pas d’index.',
                tableCase: 'La table « {{name}} » n’est pas en {{style}}.',
                columnCase:
                    'La colonne « {{table}}.{{name}} » n’est pas en {{style}}.',
                tableSingular:
                    'La table « {{table}} » est au singulier, mais la plupart des tables sont au pluriel.',
                tablePlural:
                    'La table « {{table}} » est au pluriel, mais la plupart des tables sont au singulier.',
            },
            rules: {
                'table-without-primary-key': {
                    title: 'Table sans clé primaire',
                    description: 'Chaque table devrait avoir une clé primaire.',
                },
                'foreign-key-without-index': {
                    title: 'Clé étrangère sans index',
                    description:
                        'Les jointures et suppressions sur la table parente sont lentes sans index sur la colonne de clé étrangère.',
                },
                'foreign-key-type-mismatch': {
                    title: 'Type de clé étrangère différent de la colonne référencée',
                    description:
                        'Les deux colonnes d’une relation devraient avoir le même type.',
                },
                'nullable-in-unique-key': {
                    title: 'Colonne nullable dans une clé unique',
                    description:
                        'La plupart des bases acceptent plusieurs NULL dans une clé unique, qui n’impose donc pas ce qu’elle semble imposer.',
                },
                'duplicate-index': {
                    title: 'Index en double',
                    description:
                        'Deux index sur les mêmes colonnes, ou un index qui répète la clé primaire.',
                },
                'overlapping-index': {
                    title: 'Index qui se chevauchent',
                    description:
                        'Un index qui n’est que le début d’un autre index augmente le coût d’écriture sans bénéfice.',
                },
                'naming-case': {
                    title: 'Style de nommage incohérent',
                    description: 'Mélange de snake_case et de camelCase.',
                },
                'naming-plural': {
                    title: 'Nombre incohérent dans les noms de tables',
                    description:
                        'Mélange de noms de tables au singulier et au pluriel.',
                },
                'reserved-word': {
                    title: 'Mot réservé utilisé comme nom',
                    description:
                        'Les noms qui sont des mots réservés SQL doivent être entre guillemets partout.',
                },
                'orphan-table': {
                    title: 'Table sans relations',
                    description:
                        'Une table que rien ne référence et qui ne référence rien.',
                },
                'missing-table-description': {
                    title: 'Table sans description',
                    description: 'Documentez à quoi sert chaque table.',
                },
                'varchar-without-length': {
                    title: 'varchar sans longueur',
                    description:
                        'Sous SQL Server, un varchar nu fait un caractère ; MySQL et MariaDB le refusent.',
                },
            },
        },
        lintSettings: {
            title: 'Paramètres du lint',
            description:
                'Choisissez les règles appliquées à ce diagramme et leur gravité.',
            rules: 'Règles',
            enabledCount: '{{enabled}} sur {{total}} activées',
            enableRule: 'Activer {{title}}',
            severityFor: 'Gravité de {{title}}',
            severity: {
                error: 'Erreur',
                warning: 'Avertissement',
                info: 'Info',
            },
            naming: 'Nommage',
            nameStyle: 'Style de nom',
            styleAuto: 'Détecter depuis le diagramme',
            tableNames: 'Noms de tables',
            tablesConsistent: 'Cohérents',
            tablesPlural: 'Pluriel',
            tablesSingular: 'Singulier',
            tablesAny: 'Ne pas vérifier',
            reset: 'Rétablir les valeurs par défaut',
            cancel: 'Annuler',
            save: 'Enregistrer',
        },
    },
    workspace: {
        lockedReason: {
            takenSelf:
                'Ce diagramme est ouvert en édition dans un autre onglet ou une autre fenêtre, il est donc en lecture seule ici.',
            takenOther:
                '{{holder}} modifie ce diagramme, il est donc en lecture seule pour vous pour le moment.',
            someoneElse: 'Quelqu’un d’autre',
            unbound:
                'Ce diagramme n’est dans aucun projet, il est donc en lecture seule. Déplacez-le dans un projet pour le modifier.',
            lost: 'Vous n’avez plus accès à ce diagramme sur le serveur, il est donc en lecture seule.',
            viewerProject:
                'Vous avez un accès en lecture seule à {{project}}. Demandez le rôle Éditeur à un administrateur pour faire des modifications.',
            viewerThis:
                'Vous avez un accès en lecture seule à ce projet. Demandez le rôle Éditeur à un administrateur pour faire des modifications.',
            error: 'Impossible de joindre le serveur, ce diagramme est donc en lecture seule pour le moment.',
        },
        publishStatus: {
            notSynced: 'Non synchronisé avec le serveur',
            notPublished: 'Non publié',
            published: 'Publié v{{version}}',
            publishedChanges: 'Publié v{{version}}, modifications non publiées',
        },
        shareLinks: {
            access: {
                anyone: 'Toute personne ayant le lien',
                signed_in: 'Utilisateurs connectés uniquement',
                off: 'Désactivé',
            },
            status: {
                active: 'Actif',
                off: 'Désactivé',
                expired: 'Expiré',
                revoked: 'Révoqué',
            },
            expiry: {
                revoked: 'Révoqué {{when}}',
                never: 'N’expire jamais',
                expired: 'Expiré {{when}}',
                expires: 'Expire {{when}}',
            },
        },
        viewer: {
            unnamedTable: 'sans nom',
        },
        lastSaved: 'Enregistré {{when}}',
        diagramSummary: {
            table_one: '{{count}} table',
            table_other: '{{count}} tables',
            relationship_one: '{{count}} relation',
            relationship_other: '{{count}} relations',
        },
        accessBanner: {
            moveAria: 'Projet dans lequel déplacer ce diagramme',
            choosePlaceholder: 'Choisir un projet…',
            move: 'Déplacer dans le projet',
            askAdmin:
                'Demandez à un administrateur de vous ajouter à un projet.',
            retry: 'Réessayer',
            takenHint:
                'Cette personne doit quitter le diagramme avant que vous puissiez continuer à travailler.',
            takenSelfHint:
                'Fermez l’autre onglet ou l’autre fenêtre pour continuer à travailler ici.',
            poke: 'Solliciter',
            poking: 'Envoi…',
            pokeWaiting: 'En attente de réponse…',
            pokeLoading: 'Chargement…',
            pokeAgainIn: 'Solliciter de nouveau dans {{time}}',
            pokeHint: 'Demander à {{holder}} de quitter ce diagramme',
            pokeSent:
                'Demande envoyée. En attente de la réponse de {{holder}}… ({{seconds}} s)',
            pokeDeclined: 'Votre demande a été refusée ; veuillez réessayer.',
            pokeUnanswered: '{{holder}} n’a pas répondu. Veuillez réessayer.',
            pokeAccepted:
                '{{holder}} a quitté le diagramme. Chargement de la dernière version…',
        },
        poke: {
            request: {
                title: '{{requester}} souhaite modifier ce diagramme',
                description:
                    'On vous demande de quitter le diagramme. Si vous acceptez, vos dernières modifications sont d’abord enregistrées, puis le diagramme passe en lecture seule pour vous. Si vous refusez, la personne en est informée et vous pouvez continuer à travailler.',
                decline: 'Refuser',
                agree: 'Accepter et quitter',
                saving: 'Enregistrement…',
                failedTitle: 'Impossible de répondre à la demande',
                saveFailedTitle:
                    'Vos modifications n’ont pas pu être enregistrées',
                saveFailed:
                    'Vous restez l’éditeur de ce diagramme. Réessayez ou refusez la demande.',
            },
        },
        diagramAccess: {
            backToProjects: 'Retour aux projets',
            projectNotFound: 'Projet introuvable',
            projectNotFoundDetail:
                'Il n’existe pas, ou vous n’y avez pas été ajouté.',
            diagramNotFound: 'Diagramme introuvable',
            diagramNotFoundDetail:
                'Il n’est pas dans ce projet, ou vous n’y avez pas accès.',
            openFailed: 'Impossible d’ouvrir ce diagramme',
            retry: 'Réessayer',
            unpublished:
                'Ce diagramme n’a pas encore été publié. Demandez à un éditeur de le publier.',
        },
        newDiagram: {
            defaultName: 'Diagramme sans titre',
            title: 'Nouveau diagramme',
            description:
                'Il sera créé dans {{project}}, et toutes les personnes qui y sont affectées pourront l’ouvrir.',
            nameLabel: 'Nom du diagramme',
            databaseType: 'Type de base de données',
            creating: 'Création…',
            create: 'Créer le diagramme',
            import: 'Importer depuis une base de données…',
        },
        projectDiagrams: {
            empty: 'Aucun diagramme dans ce projet pour l’instant.',
            table: 'Diagrammes',
            name: 'Nom',
            createdBy: 'Créé par',
            created: 'Créé',
            lastModified: 'Dernière modification',
            tables: 'Tables',
            role: {
                owner: 'Admin',
                editor: 'Éditeur',
                viewer: 'Lecteur',
            },
            savedHere: 'Enregistré dans ce navigateur',
            counts: '{{tables}}, {{relationships}}',
            actionsFor: 'Actions pour {{title}}',
            open: 'Ouvrir',
            getLatestFromServer: 'Obtenir la dernière version du serveur',
            deleteForEveryone: 'Supprimer pour tout le monde',
            deleteTitle: 'Supprimer ce diagramme ?',
            discardTitle: 'Abandonner votre copie locale ?',
            deleteDescription:
                '« {{title}} » sera supprimé pour tout le monde dans le projet. Cette action est irréversible.',
            discardDescription:
                'Les modifications de « {{title}} » non enregistrées dans le projet sont perdues, et la dernière version est téléchargée.',
            cancel: 'Annuler',
            getLatest: 'Obtenir la dernière',
        },
        projectOpen: {
            descriptionEdit:
                'Ouvrez un diagramme de ce projet, ou créez-en un nouveau.',
            descriptionView: 'Ouvrez un diagramme de ce projet.',
            searchPlaceholder: 'Rechercher des diagrammes…',
            searchLabel: 'Rechercher des diagrammes',
            noMatch: 'Aucun diagramme ne correspond à « {{query}} ».',
            cancel: 'Annuler',
            newDiagram: 'Nouveau diagramme',
            openDiagram: 'Ouvrir un diagramme',
        },
        publish: {
            published: 'Publié v{{version}}',
            failed: 'Échec de la publication',
            settingFailed: 'Impossible de modifier le paramètre',
            buttonAria: 'Publier. {{status}}',
            button: 'Publier',
            title: 'Publier le diagramme',
            description:
                '{{status}}. Les lecteurs ne voient que les versions publiées.',
            note: 'Note (facultative)',
            autoPublish: 'Publier automatiquement à chaque enregistrement',
        },
        listError: {
            retry: 'Réessayer',
        },
        autosave: {
            conflict: 'Quelqu’un d’autre a enregistré une version plus récente',
            overwriteTitle: 'Écraser la version enregistrée ?',
            overwriteBody:
                "Votre version remplace la plus récente enregistrée par quelqu'un d'autre. Ses modifications seront perdues.",
            overwriteCancel: 'Annuler',
            overwrite: 'Écraser avec la mienne',
            notSaved: 'Non enregistré',
            otherTab:
                'Ce diagramme a été modifié dans un autre onglet. Rechargez la page pour voir les changements ; enregistrer ici les remplacera.',
            volatile:
                'Ce navigateur bloque le stockage : les modifications ne sont pas enregistrées. Exportez votre diagramme avant de partir.',
            storageFailed:
                "La base de données du navigateur n'a pas pu être préparée, vos diagrammes enregistrés ne peuvent donc pas encore être affichés. Rien n'a été supprimé.",
            storageRetry: 'Réessayer',
            loadFailed:
                'Impossible de charger ce diagramme. Il est toujours enregistré ; le problème peut être temporaire.',
            loadRetry: 'Réessayer',
            notSavedRetry: 'Non enregistré. Cliquez pour réessayer',
            unsaved: 'Modifications non enregistrées',
            unsavedRetry:
                'Modifications non enregistrées. Cliquez pour enregistrer maintenant',
            saving: 'Enregistrement…',
            saved: 'Enregistré dans le projet',
        },
        share: {
            accessAnyone: 'Toute personne ayant le lien',
            accessSignedIn: 'Utilisateurs connectés',
            accessOff: 'Désactivé',
            copyFailed:
                'Échec de la copie. Sélectionnez le lien et copiez-le manuellement.',
            title: 'Partager',
            description:
                'Les liens en lecture seule affichent la dernière version publiée. Publiez pour mettre à jour ce que voient les lecteurs.',
            urlLabel: 'URL de partage',
            copied: 'Copié',
            copy: 'Copier le lien',
            urlHidden:
                'L’URL de ce lien ne peut plus être affichée. Régénérez-la pour en obtenir une nouvelle.',
            access: 'Accès',
            accessAria: 'Qui peut ouvrir ce lien',
            expires: 'Expiration',
            live: 'Mises à jour en direct',
            confirmRegenerate: 'Oui, régénérer',
            keepLink: 'Conserver',
            regenerateWarning:
                "L'URL actuelle cesse de fonctionner pour tous ceux qui l'ont.",
            regenerate: 'Régénérer',
            create: 'Créer le lien',
        },
        shareList: {
            loading: 'Chargement…',
            empty: 'Ce diagramme n’a aucun lien de partage.',
            label: 'Liens de partage',
            live: 'En direct',
            made: 'Créé',
            madeBy: 'Créé par',
            madeByDeleted: 'Créé par un utilisateur supprimé',
            confirmRevoke: 'Oui, révoquer',
            keep: 'Conserver',
            revoke: 'Révoquer',
            revokeWarning:
                'Toute personne utilisant ce lien perd l’accès immédiatement, y compris celles qui le suivent en direct. Cette action est irréversible.',
        },
        viewerPage: {
            brand: 'QBase',
            pageTitle: 'QBase - Diagramme partagé',
            titleNamed: 'QBase - {{name}}',
            loading: 'Chargement…',
            notPublishedTitle: 'Pas encore publié',
            notPublishedDetail:
                'Le lien fonctionne, mais son propriétaire n’a pas encore publié ce diagramme. Réessayez plus tard.',
            notFoundTitle: 'Lien indisponible',
            notFoundDetail: 'Ce lien n’existe pas, a expiré ou a été révoqué.',
            loginTitle: 'Connectez-vous pour voir',
            loginDetail:
                'Le propriétaire a limité ce diagramme aux utilisateurs connectés.',
            signIn: 'Se connecter',
            error: 'Impossible de charger ce diagramme.',
            retry: 'Réessayer',
            status: 'v{{version}} · lecture seule',
            statusLive: 'v{{version}} · en direct · lecture seule',
            search: 'Rechercher des tables et des champs',
        },
        viewerNode: {
            view: 'vue',
            fieldCount_one: '{{count}} champ',
            fieldCount_other: '{{count}} champs',
            unique: 'Unique',
            uniqueShort: 'UQ',
            notNull: 'Non nul',
            noFields: 'Aucun champ',
        },
    },
};
